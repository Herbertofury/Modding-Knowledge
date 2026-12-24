"""Read-only shared design-study query; never downloads or infers reuse permission."""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT = Path(__file__).resolve().parents[1] / 'data/game-design-studies.json'
SOURCE_REPOSITORY = re.compile(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+')
SOURCE_COMMIT = re.compile(r'[0-9a-f]{40}')


def validate_revisions(row):
    revisions = row.get('source_revisions', {})
    if not isinstance(revisions, dict) or ('source_revisions' in row and not revisions):
        raise ValueError('source revisions must be a nonempty repository-to-commit mapping')
    normalized = {}
    for repository, revision in revisions.items():
        if (not isinstance(repository, str) or not SOURCE_REPOSITORY.fullmatch(repository)
                or not isinstance(revision, str) or not SOURCE_COMMIT.fullmatch(revision)):
            raise ValueError('source revisions require a repository and full lowercase commit')
        key = repository.casefold()
        if key in normalized:
            raise ValueError('duplicate source repository identity')
        normalized[key] = revision

    # Bind a reviewed GitHub blob URL to its declared component pin. The
    # local query does not fetch or verify that commit or its file contents.
    url = urlsplit(row['source_url'])
    path = url.path.strip('/').split('/')
    if (url.hostname == 'github.com' and len(path) >= 5
            and path[2] == 'blob' and SOURCE_COMMIT.fullmatch(path[3].lower())):
        if normalized.get('/'.join(path[:2]).casefold()) != path[3].lower():
            raise ValueError('pinned source URL does not match declared repository revision')


def validate(data):
    if type(data.get('schema_version')) is not int or data['schema_version'] != 1:
        raise ValueError('unsupported study schema')
    records = data['records']
    ids = [row['id'] for row in records]
    if len(ids) != len(set(ids)):
        raise ValueError('duplicate study identity')
    if records != sorted(records, key=lambda row: row['name'].casefold()):
        raise ValueError('studies must be name sorted')
    for row in records:
        if row['kind'] not in ('inspiration', 'foundation_candidate'):
            raise ValueError('unknown study kind')
        if row['evaluation'] != 'not_tested':
            raise ValueError('measured claims require a new evidence contract')
        for field in ('name', 'source_url', 'review_basis', 'study_question', 'reuse', 'windows'):
            if not isinstance(row.get(field), str) or not row[field].strip():
                raise ValueError('missing field: ' + field)
        if not row['source_url'].startswith('https://'):
            raise ValueError('HTTPS source required')
        if row['kind'] == 'foundation_candidate':
            if not isinstance(row.get('asset_rights'), str) or not row['asset_rights'].strip():
                raise ValueError('foundation candidate requires separate asset rights screening')
        validate_revisions(row)
        if row['kind'] == 'inspiration' and row['catalog_ref'] != row['id']:
            raise ValueError('inspiration must reference its canonical identity')
    return records


def query(data, kind=None, catalog=None):
    records = validate(data)
    index = None
    if catalog is not None:
        if catalog['catalogId'] != data['catalog']['catalog_id']:
            raise ValueError('wrong source catalog')
        index = {row['id']: row for row in catalog['items']}
        if len(index) != len(catalog['items']):
            raise ValueError('duplicate source catalog identity')
    result = []
    for row in records:
        if kind and row['kind'] != kind:
            continue
        out = dict(row)
        ref = row['catalog_ref']
        out['resolution'] = 'not_requested' if index is None else ('not_applicable' if ref is None else ('resolved' if ref in index else 'missing'))
        # Missing references remain explicit, never silently match by display name.
        result.append(out)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kind', choices=['inspiration', 'foundation_candidate'])
    parser.add_argument('--catalog', type=Path, help='Local Games data/catalog.json; no network request')
    args = parser.parse_args()
    catalog = json.loads(args.catalog.read_text(encoding='utf-8')) if args.catalog else None
    print(json.dumps(query(json.loads(DEFAULT.read_text(encoding='utf-8')), args.kind, catalog), indent=2))
