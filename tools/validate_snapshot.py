"""Read-only independent verification of the built public snapshot."""
import hashlib
import json
import math
import os
import re
import sqlite3
import stat
import tempfile
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REVISION = 'reviewed-public-facts-2026-11-14'
OBSERVATION_KEYS = ['id','entity_id','source_id','source_url','predicate','value',
                    'observed_unix','applicable_build','mod_version','completeness',
                    'policy_revision']
SCHEMA_VERBATIM = re.compile(
    r"""(--(?:[^\r\n]|\r(?!\n))*|/\*[\s\S]*?\*/|'(?:''|[^'])*'|"(?:""|[^"])*"|"""
    r"""`(?:``|[^`])*`|\[[^\]]*\])"""
)


def require(condition, message):
    # Unlike assert, validation must remain active under python -O.
    if not condition:
        raise ValueError(message)


def strict_json(raw):
    # A hash of ambiguous JSON is not an exact reviewed structural manifest.
    # Match the public consumer boundary: reject duplicate decoded keys and
    # non-finite values rather than selecting a convenient last occurrence.
    def object_pairs(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'Duplicate JSON key in snapshot evidence')
            result[key] = value
        return result

    def finite_float(value):
        parsed = float(value)
        require(math.isfinite(parsed), 'Non-finite JSON number in snapshot evidence')
        return parsed

    def reject_constant(_):
        raise ValueError('Non-finite JSON number in snapshot evidence')

    return json.loads(raw, object_pairs_hook=object_pairs,
                      parse_float=finite_float, parse_constant=reject_constant)


def schema_signature(conn):
    return conn.execute(
        'select type,name,tbl_name,sql from main.sqlite_schema order by type,name'
    ).fetchall()


def trusted_schema_variants(sql):
    # Rewrite only formatting in the trusted DDL, never the observed schema
    # or the bytes inside SQL literals, delimited identifiers, or comments.
    segments = SCHEMA_VERBATIM.split(sql)
    yield sql
    for ending in ('\n', '\r\n'):
        alternate = ''.join(
            part if i % 2 else part.replace('\r\n', '\n').replace('\n', ending)
            for i, part in enumerate(segments)
        )
        if alternate != sql:
            yield alternate


def matches_storage_schema(conn, sql):
    actual = schema_signature(conn)
    for ddl in trusted_schema_variants(sql):
        with closing(sqlite3.connect(':memory:')) as expected:
            expected.executescript(ddl)
            if schema_signature(expected) == actual:
                return True
    return False


def validate_contents(conn, bundle):
    require(conn.execute('pragma user_version').fetchone() == (1,), 'Unsupported schema version')
    # The downloadable SQLite file exposes all stored objects, not just the
    # columns selected below. Compile the checked-in schema with this SQLite
    # to reject extra objects/columns before querying the snapshot's tables.
    ddl = (ROOT/'src/schema.sql').read_bytes().decode('utf-8')
    require(matches_storage_schema(conn, ddl), 'Snapshot storage schema mismatch')
    require(conn.execute('pragma integrity_check').fetchall() == [('ok',)], 'Integrity check failed')
    require(conn.execute('pragma foreign_key_check').fetchall() == [], 'Foreign key check failed')
    require(conn.execute('select count(*) from refresh_attempts').fetchone() == (0,),
            'Unreviewed refresh attempts in public snapshot')
    games = dict(conn.execute('select id,name from games'))
    require(games == bundle['games'], 'Game manifest mismatch')
    entity_keys = ['id', 'game_id', 'kind', 'name']
    entities = [dict(zip(entity_keys, row)) for row in conn.execute(
        'select id,game_id,kind,name from entities order by id')]
    # Manifest entities may carry provenance metadata not persisted by the native seeder.
    expected_entities = [{key: row[key] for key in entity_keys} for row in bundle['entities']]
    require(entities == sorted(expected_entities, key=lambda r: r['id']), 'Entity manifest mismatch')
    revisions = bundle.get('source_policy_revisions', {})
    sources = conn.execute(
        'select id,policy_url,can_retain,can_publish,policy_revision from sources order by id'
    ).fetchall()
    expected_sources = sorted((ident, url, 1, 1, revisions.get(ident, DEFAULT_REVISION))
                              for ident, url in bundle['sources'].items())
    require(sources == expected_sources, 'Source policy manifest mismatch')
    rows = [dict(zip(OBSERVATION_KEYS, row)) for row in conn.execute(
        'select ' + ','.join(OBSERVATION_KEYS) + ' from observations order by id')]
    require(rows == sorted(bundle['observations'], key=lambda r: r['id']), 'Observation manifest mismatch')
    for row in rows:
        if row['predicate'] == 'conditional_plugin_metadata':
            value = strict_json(row['value'])
            require(isinstance(value, dict) and value.get('condition_evaluation') == 'not_evaluated'
                    and 'plugin_metadata' in value, 'Invalid unevaluated LOOT metadata')
    require(any(row['predicate'] == 'unevaluated_source_context' for row in rows),
            'Missing unevaluated source context')
    return {'entities': len(entities), 'observations': len(rows),
            'source_scopes': len(sources), 'game_namespaces': len(games)}


def snapshot_identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def require_standalone(path):
    require(not any(os.path.lexists(str(path) + suffix) for suffix in ('-wal', '-shm', '-journal')),
            'Snapshot must be a closed standalone SQLite file without sidecars')


def open_snapshot(name, flags):
    return os.open(name, flags | getattr(os, 'O_NONBLOCK', 0))


def selected_file_identity(info):
    return (info.st_dev, info.st_ino)


def capture_snapshot(path):
    require_standalone(path)
    selected = path.stat()
    require(stat.S_ISREG(selected.st_mode), 'Snapshot must be a regular file')

    with open(path, 'rb', opener=open_snapshot) as stream:
        before = os.fstat(stream.fileno())
        # Windows pathname metadata can lag the opened file's timestamps
        # after a SQLite write. Match the selected file's stable ID here,
        # then compare size/timestamps only between opened-handle stats.
        require(stat.S_ISREG(before.st_mode) and
                selected_file_identity(selected) == selected_file_identity(before),
                'Snapshot changed before validation')
        raw = stream.read()
        after = os.fstat(stream.fileno())
        require(snapshot_identity(before) == snapshot_identity(after) and len(raw) == after.st_size,
                'Snapshot changed while reading')
    return raw, snapshot_identity(after)


def validate_captured(snapshot, bundle):
    # The normal rollback-journal snapshot can be checked directly in memory.
    # SQLite deserialize cannot read WAL-mode headers even if fully closed
    # and checkpointed. Older SQLite builds may also lack deserialize.
    with closing(sqlite3.connect(':memory:')) as conn:
        if hasattr(conn, 'deserialize') and snapshot[18:20] != b'\x02\x02':
            conn.deserialize(snapshot)
            conn.execute('pragma query_only=on')
            return validate_contents(conn, bundle)
    # Preserve support for a valid standalone WAL-mode file or a SQLite
    # build without deserialize, using one private, automatically removed
    # byte-identical temporary copy. Immutable open cannot apply sidecars.
    with tempfile.TemporaryDirectory(prefix='knowledge-verify-') as folder:
        staged = Path(folder)/'snapshot.sqlite'
        with staged.open('xb') as stream:
            stream.write(snapshot)
        with closing(sqlite3.connect(staged.as_uri() + '?mode=ro&immutable=1', uri=True)) as conn:
            return validate_contents(conn, bundle)


def validate_snapshot(path, bundle_path):
    path = Path(path).resolve()
    bundle_path = Path(bundle_path)
    bundle_bytes = bundle_path.read_bytes()
    bundle = strict_json(bundle_bytes)
    require(isinstance(bundle, dict), 'Invalid reviewed manifest object')
    # Bind the receipt to one captured byte image. Opening SQLite from the
    # path and hashing a second read can attest a different replacement,
    # and reading a live WAL can include rows absent from the packaged file.
    snapshot, identity = capture_snapshot(path)
    counts = validate_captured(snapshot, bundle)
    require_standalone(path)
    try:
        selected = path.stat()
        require(stat.S_ISREG(selected.st_mode), 'Snapshot changed during validation')
        with open(path, 'rb', opener=open_snapshot) as current_stream:
            current = os.fstat(current_stream.fileno())
            require(stat.S_ISREG(current.st_mode) and
                    selected_file_identity(selected) == selected_file_identity(current) and
                    snapshot_identity(current) == identity,
                    'Snapshot changed during validation')
    except OSError:
        raise ValueError('Snapshot changed during validation') from None
    require_standalone(path)
    return {'sqlite_version': sqlite3.sqlite_version,
            'snapshot_sha256': hashlib.sha256(snapshot).hexdigest(),
            'source_manifest_sha256': hashlib.sha256(bundle_bytes).hexdigest(),
            **counts, 'exact_manifest_equality': True, 'integrity': 'ok',
            'foreign_key_violations': 0,
            'scope': 'Snapshot contents matched reviewed manifest; no native game/provider condition evaluation'}


if __name__ == '__main__':
    print(json.dumps(validate_snapshot(sys.argv[1], ROOT/'data/reviewed-bundle.json'), indent=2))
