"""Explicit, pinned reviewed game collections. Never fetch data or self-grant policy."""
import hashlib, json, re
from urllib.parse import urlsplit
from pathlib import Path

SCHEMA='athena-reviewed-observations-v1'
ENTITY_KEYS={'id','game_id','kind','name'}
OBS_KEYS={'id','entity_id','source_id','source_url','predicate','value','observed_unix','applicable_build','mod_version','completeness','policy_revision'}
KINDS={'creator','mod','release','tool','guide','warning'}
GAME_IDS={'minecraft-java','minecraft-bedrock','minecraft-family','skyrim-se','skyrim-vr','sims4','fallout4','fallout4-vr','cyberpunk2077','oblivion','oblivion-remastered','oblivion-family','sims3'}
PRIVATE=re.compile(r'(?:drive\.google\.com|docs\.google\.com|chatgpt\.com|libfile_|Sentinel_|TaskTopic_|/agent_notes|/workspace/|@hotmail\.com|Bearer\s+[A-Za-z0-9_\-]+|AKIA[A-Z0-9]{16})',re.I)
def strict(raw):
    def pairs(ps):
        d={}
        for k,v in ps:
            if k in d:raise ValueError('duplicate JSON key')
            d[k]=v
        return d
    def bad(c):raise ValueError('nonfinite JSON')
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=bad)
def canonical_url(raw):
    if not isinstance(raw,str) or not raw or any(c.isspace() or ord(c)<32 or c in '\\?#' for c in raw) or PRIVATE.search(raw):return False
    u=urlsplit(raw)
    return u.scheme=='https' and u.hostname and '.' in u.hostname and u.netloc==u.hostname and not u.hostname.endswith(('.local','.internal')) and not u.query and not u.fragment

def admit_collection_packs(bundle,root):
    config=root/'config/collection-packs.json'
    if not config.exists():return
    policy=strict(config.read_text(encoding='utf-8'))
    if policy['schema']!=1:raise ValueError('Unsupported collection policy')
    entity={x['id'].casefold():x for x in bundle['entities']}
    obs={x['id'].casefold():x for x in bundle['observations']}
    for name,grant in sorted(policy['packs'].items()):
        if not re.fullmatch(r'[a-z0-9-]+\.json',name):raise ValueError('Unsafe pack name')
        raw=(root/'data/collections'/name).read_bytes().replace(b'\r\n',b'\n')
        if hashlib.sha256(raw).hexdigest()!=grant['sha256_lf']:raise ValueError('Unpinned collection bytes')
        if PRIVATE.search(raw.decode('utf-8')):raise ValueError('Private reference in public pack')
        p=strict(raw)
        if p['schema']!=SCHEMA or set(p['games'])!=set(grant['games']) or not set(p['games'])<=GAME_IDS:raise ValueError('Unreviewed game namespace')
        for gid,label in p['games'].items():
            if gid in bundle['games'] and bundle['games'][gid]!=label:raise ValueError('Game identity conflict')
            bundle['games'][gid]=label
        if set(p['sources'])!=set(grant['sources']) or set(p['sources'])!=set(p['source_policy_revisions']):raise ValueError('Source policy mismatch')
        for sid,approved in grant['sources'].items():
            if approved['allow_retain'] is not True or approved['allow_publish'] is not True or not canonical_url(approved['policy_url']) or p['sources'][sid]!=approved['policy_url'] or p['source_policy_revisions'][sid]!=approved['revision']:raise ValueError('Unapproved source')
            if sid in bundle['sources'] and (bundle['sources'][sid]!=approved['policy_url'] or bundle['source_policy_revisions'].get(sid,'reviewed-public-facts-2026-11-14')!=approved['revision']):raise ValueError('Source policy conflict')
            bundle['sources'][sid]=approved['policy_url'];bundle['source_policy_revisions'][sid]=approved['revision']
        for e in p['entities']:
            if set(e)!=ENTITY_KEYS or not all(isinstance(v,str) and v for v in e.values()) or e['game_id'] not in p['games'] or e['kind'] not in KINDS:raise ValueError('Invalid entity')
            k=e['id'].casefold()
            if k in entity:
                if any(entity[k].get(field)!=e[field] for field in ENTITY_KEYS):raise ValueError('Conflicting entity identity '+e['id'])
            else:entity[k]=e;bundle['entities'].append(e)
        for row in p['observations']:
            if set(row)!=OBS_KEYS or not all(isinstance(row[k],str) and row[k] for k in OBS_KEYS-{'observed_unix'}) or type(row['observed_unix']) is not int or row['observed_unix']<0 or row['completeness'] not in {'partial','unknown','complete'}:raise ValueError('Invalid observation')
            e=entity.get(row['entity_id'].casefold());sid=row['source_id'];u=row['source_url']
            if not e or e['id']!=row['entity_id'] or e['game_id'] not in p['games'] or sid not in grant['sources'] or row['policy_revision']!=grant['sources'][sid]['revision'] or not canonical_url(u) or urlsplit(u).hostname not in grant['sources'][sid]['hosts']:raise ValueError('Observation escaped reviewed scope')
            strict(row['value'])
            key=row['id'].casefold()
            if key in obs:
                if obs[key]!=row:raise ValueError('Conflicting observation identity')
            else:obs[key]=row;bundle['observations'].append(row)
