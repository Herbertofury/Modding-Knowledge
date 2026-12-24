"""Synthetic validator regressions; these are not native Rust/game acceptance."""
import copy
import hashlib
from contextlib import closing
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('validate_snapshot', ROOT/'tools/validate_snapshot.py')
validator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validator)


class SnapshotValidation(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:')
        self.addCleanup(self.conn.close)
        self.conn.executescript((ROOT/'src/schema.sql').read_text(encoding='utf-8'))
        self.bundle = {
            'games': {'game': 'Game'},
            'sources': {'source': 'https://example.org/policy'},
            'source_policy_revisions': {'source': 'reviewed-test'},
            'entities': [{'id': 'guide', 'game_id': 'game', 'kind': 'guide', 'name': 'Guide'}],
            'observations': [dict(zip(validator.OBSERVATION_KEYS, [
                'observation', 'guide', 'source', 'https://example.org/source',
                'unevaluated_source_context', '{}', 1, 'unverified', 'unverified',
                'partial', 'reviewed-test']))]}
        self.conn.execute('insert into games values (?,?)', ('game', 'Game'))
        self.conn.execute('insert into sources values (?,?,?,?,?)',
                          ('source', 'https://example.org/policy', 1, 1, 'reviewed-test'))
        self.conn.execute('insert into entities values (?,?,?,?)', ('guide', 'game', 'guide', 'Guide'))
        self.conn.execute('insert into observations values (?,?,?,?,?,?,?,?,?,?,?)',
                          list(self.bundle['observations'][0].values()))

    def write_snapshot_pair(self, folder):
        path = Path(folder)/'snapshot.sqlite'
        manifest = Path(folder)/'manifest.json'
        self.conn.commit()
        path.write_bytes(self.conn.serialize())
        manifest.write_text(json.dumps(self.bundle), encoding='utf-8')
        return path, manifest

    def test_receipt_hashes_exact_standalone_file_and_preserves_it(self):
        with tempfile.TemporaryDirectory() as folder:
            path, manifest = self.write_snapshot_pair(folder)
            original = path.read_bytes()
            receipt = validator.validate_snapshot(path, manifest)
            self.assertEqual(receipt['snapshot_sha256'], hashlib.sha256(original).hexdigest())
            self.assertEqual(receipt['source_manifest_sha256'], hashlib.sha256(manifest.read_bytes()).hexdigest())
            self.assertTrue(receipt['exact_manifest_equality'])
            self.assertEqual(receipt['observations'], 1)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(set(Path(folder).iterdir()), {path, manifest})

    def test_ambiguous_manifest_cannot_inherit_snapshot_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            path, manifest = self.write_snapshot_pair(folder)
            original = path.read_bytes()
            valid = manifest.read_bytes()
            cases = [
                b'{"games":{"wrong":"Other"},' + valid[1:],
                b'{"g\\u0061mes":{"wrong":"Other"},' + valid[1:],
                valid.replace(b'"game": "Game"', b'"game": "Other", "game": "Game"', 1),
                b'{"review_metadata":NaN,' + valid[1:],
                b'{"review_metadata":Infinity,' + valid[1:],
                b'{"review_metadata":1e999,' + valid[1:],
            ]
            for raw in cases:
                with self.subTest(raw_prefix=raw[:60]):
                    self.assertNotEqual(raw, valid)
                    manifest.write_bytes(raw)
                    # Refuse before even capturing an otherwise valid snapshot.
                    with patch.object(validator, 'capture_snapshot',
                                      side_effect=AssertionError('Snapshot opened for ambiguous manifest')):
                        with self.assertRaisesRegex(ValueError, 'Duplicate JSON key|Non-finite JSON number'):
                            validator.validate_snapshot(path, manifest)
                    self.assertEqual(path.read_bytes(), original)
                    self.assertEqual(manifest.read_bytes(), raw)
            manifest.write_bytes(valid)
            self.assertTrue(validator.validate_snapshot(path, manifest)['exact_manifest_equality'])

    def test_ambiguous_unevaluated_loot_evidence_cannot_pass_exact_equality(self):
        row = dict(self.bundle['observations'][0], id='loot-fixture',
                   predicate='conditional_plugin_metadata',
                   value='{"condition_evaluation":"not_evaluated","plugin_metadata":{"name":"Example.esp"}}')
        self.bundle['observations'].append(row)
        self.conn.execute('insert into observations values (?,?,?,?,?,?,?,?,?,?,?)',
                          [row[key] for key in validator.OBSERVATION_KEYS])
        valid = row['value']
        self.assertEqual(validator.validate_contents(self.conn, self.bundle)['observations'], 2)
        cases = [
            '{"condition_evaluation":"evaluated","condition_evaluation":"not_evaluated","plugin_metadata":{"name":"Example.esp"}}',
            '{"condition_evaluation":"not_evaluated","plugin_metadata":{"name":"Wrong.esp","\\u006eame":"Example.esp"}}',
            '{"condition_evaluation":"not_evaluated","plugin_metadata":{"value":NaN}}',
            '{"condition_evaluation":"not_evaluated","plugin_metadata":{"value":-Infinity}}',
            '{"condition_evaluation":"not_evaluated","plugin_metadata":{"value":1e999}}',
            '[]',
        ]
        for raw in cases:
            with self.subTest(raw=raw):
                # Both SQLite and the manifest carry identical bytes, but
                # equality alone cannot certify ambiguous parsed evidence.
                row['value'] = raw
                self.conn.execute('update observations set value=? where id=?', (raw, row['id']))
                with self.assertRaisesRegex(ValueError, 'Duplicate JSON key|Non-finite JSON number|Invalid unevaluated LOOT metadata'):
                    validator.validate_contents(self.conn, self.bundle)
                self.assertEqual(self.conn.execute('select value from observations where id=?',
                                                  (row['id'],)).fetchone(), (raw,))
        row['value'] = valid
        self.conn.execute('update observations set value=? where id=?', (valid, row['id']))
        self.assertEqual(validator.validate_contents(self.conn, self.bundle)['observations'], 2)

    def test_replacement_after_content_checks_cannot_inherit_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            path, manifest = self.write_snapshot_pair(folder)
            replacement = Path(folder)/'replacement.sqlite'
            replacement.write_bytes(b'unreviewed replacement bytes')
            original_validate = validator.validate_contents

            def replace_after_checks(conn, bundle):
                counts = original_validate(conn, bundle)
                replacement.replace(path)
                return counts

            with patch.object(validator, 'validate_contents', side_effect=replace_after_checks):
                with self.assertRaisesRegex(ValueError, 'Snapshot changed during validation'):
                    validator.validate_snapshot(path, manifest)
            self.assertEqual(path.read_bytes(), b'unreviewed replacement bytes')

    def test_path_timestamp_lag_does_not_override_opened_handle_metadata(self):
        with tempfile.TemporaryDirectory() as folder:
            path, manifest = self.write_snapshot_pair(folder)
            original_stat = Path.stat

            def stale_path_stat(candidate, *args, **kwargs):
                observed = original_stat(candidate, *args, **kwargs)
                if candidate != path:
                    return observed
                # NTFS can return stale pathname metadata while fstat
                # retrieves the current file information from its handle.
                class StaleStat:
                    st_mtime_ns = observed.st_mtime_ns - 1

                    def __getattr__(self, name):
                        return getattr(observed, name)

                return StaleStat()

            with patch.object(Path, 'stat', stale_path_stat):
                receipt = validator.validate_snapshot(path, manifest)
            self.assertEqual(receipt['snapshot_sha256'], hashlib.sha256(path.read_bytes()).hexdigest())

    def test_closed_checkpointed_wal_mode_remains_a_valid_standalone_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            path, manifest = self.write_snapshot_pair(folder)
            with closing(sqlite3.connect(path)) as writer:
                self.assertEqual(writer.execute('pragma journal_mode=wal').fetchone()[0], 'wal')
            self.assertFalse(Path(str(path)+'-wal').exists())
            original = path.read_bytes()
            self.assertEqual(original[18:20], b'\x02\x02')
            receipt = validator.validate_snapshot(path, manifest)
            self.assertTrue(receipt['exact_manifest_equality'])
            self.assertEqual(receipt['snapshot_sha256'], hashlib.sha256(original).hexdigest())
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(set(Path(folder).iterdir()), {path, manifest})

    def test_live_wal_cannot_supply_rows_missing_from_the_hashed_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path, manifest = self.write_snapshot_pair(folder)
            with closing(sqlite3.connect(path)) as writer:
                writer.execute("update games set name='Not the reviewed game'")
                writer.commit()
                self.assertEqual(writer.execute('pragma journal_mode=wal').fetchone()[0], 'wal')
                writer.execute("update games set name='Game'")
                writer.commit()
                wal = Path(str(path)+'-wal')
                self.assertTrue(wal.is_file())
                # The open database includes the reviewed row, but its main
                # file alone still contains the older value. Refuse this input
                # rather than issue a receipt for bytes that need a sidecar.
                before = path.read_bytes()
                self.assertEqual(writer.execute('select name from games').fetchone(), ('Game',))
                with self.assertRaisesRegex(ValueError, 'standalone SQLite file'):
                    validator.validate_snapshot(path, manifest)
                self.assertEqual(path.read_bytes(), before)
                self.assertTrue(wal.is_file())

    def test_valid_fixture(self):
        self.assertEqual(validator.validate_contents(self.conn, self.bundle),
                         {'entities': 1, 'observations': 1, 'source_scopes': 1, 'game_namespaces': 1})

    def test_tampering_rejected(self):
        for statement in [
            "update games set name='Changed'",
            "update entities set name='Changed'",
            "update sources set policy_url='https://example.org/other'",
            "update sources set can_publish=0",
            "update sources set can_retain=0",
            "update sources set policy_revision='other'",
            "update observations set value='changed'",
            "insert into games values ('extra','Extra')",
            "insert into entities values ('extra','game','guide','Extra')",
            "insert into sources values ('extra','https://example.org',1,1,'reviewed-test')",
            "pragma user_version=2",
            "insert into refresh_attempts values (1,\'source\',1,\'failed\',\'unreviewed response body\')",
        ]:
            with self.subTest(statement=statement):
                self.conn.execute('savepoint mutation')
                self.conn.execute(statement)
                with self.assertRaises(ValueError):
                    validator.validate_contents(self.conn, self.bundle)
                self.conn.execute('rollback to mutation')
                self.conn.execute('release mutation')

    def test_entity_manifest_provenance_is_not_a_storage_column(self):
        self.bundle['entities'][0]['source_id'] = 'source'
        validator.validate_contents(self.conn, self.bundle)

    def test_rejects_unreviewed_schema_objects_and_columns(self):
        mutations = [
            ("create table extra_payload (value text)",
             "insert into extra_payload values ('synthetic unreviewed row')"),
            ("alter table games add column extra_payload text",
             "update games set extra_payload='synthetic unreviewed field'"),
            ("create view extra_view as select id from games",),
            ("create trigger extra_trigger after insert on games begin select 1; end",),
            ("create index extra_index on games(name)",),
            ("drop index observations_entity_time",),
        ]
        for statements in mutations:
            with self.subTest(statements=statements):
                self.conn.execute('savepoint schema_mutation')
                try:
                    for statement in statements:
                        self.conn.execute(statement)
                    with self.assertRaisesRegex(ValueError, 'Snapshot storage schema mismatch'):
                        validator.validate_contents(self.conn, self.bundle)
                finally:
                    self.conn.execute('rollback to schema_mutation')
                    self.conn.execute('release schema_mutation')

    def test_portable_lf_and_crlf_schema_signatures_in_both_directions(self):
        lf = (ROOT/'src/schema.sql').read_bytes().decode('utf-8').replace('\r\n', '\n')
        crlf = lf.replace('\n', '\r\n')
        signatures = []
        for sqlite_ddl in (lf, crlf):
            with closing(sqlite3.connect(':memory:')) as conn:
                conn.executescript(sqlite_ddl)
                signatures.append(validator.schema_signature(conn))
                for trusted_ddl in (lf, crlf):
                    with self.subTest(trusted_crlf='\r' in trusted_ddl, sqlite_crlf='\r' in sqlite_ddl):
                        self.assertTrue(validator.matches_storage_schema(conn, trusted_ddl))
        self.assertNotEqual(*signatures)

    def test_never_rewrites_line_endings_in_quoted_names_or_literals(self):
        ddl = ("CREATE TABLE \"line\nname\" (\n"
               "  [other\ncolumn] TEXT DEFAULT 'first''piece\nsecond',\n"
               "  `third\ncolumn` TEXT\n"
               ");\n")
        exact_crlf_format = ("CREATE TABLE \"line\nname\" (\r\n"
                             "  [other\ncolumn] TEXT DEFAULT 'first''piece\nsecond',\r\n"
                             "  `third\ncolumn` TEXT\r\n"
                             ");\r\n")
        self.assertEqual(list(validator.trusted_schema_variants(ddl)), [ddl, exact_crlf_format])
        for target in (exact_crlf_format, ddl.replace('\n', '\r\n')):
            with closing(sqlite3.connect(':memory:')) as conn:
                conn.executescript(target)
                self.assertEqual(validator.matches_storage_schema(conn, ddl), target == exact_crlf_format)

    def test_default_source_revision(self):
        bundle = copy.deepcopy(self.bundle)
        bundle.pop('source_policy_revisions')
        self.conn.execute('update sources set policy_revision=?', (validator.DEFAULT_REVISION,))
        validator.validate_contents(self.conn, bundle)

    def test_missing_context_rejected_even_if_manifest_matches(self):
        self.bundle['observations'][0]['predicate'] = 'other'
        self.conn.execute("update observations set predicate='other'")
        with self.assertRaisesRegex(ValueError, 'Missing unevaluated'):
            validator.validate_contents(self.conn, self.bundle)
