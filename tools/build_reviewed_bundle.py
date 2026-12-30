"""Deterministically combine only checked-in reviewed public projections. No network."""
import json
from reviewed_distributor_packs import admit_distributor_packs
from admit_collection_packs import admit_collection_packs
from refresh_modrinth import ID, ORIGIN, check_policy
from pathlib import Path
def verified_creator_memberships(projects, memberships, approved_project_ids):
    """Bind a retained membership to the exact reviewed project and account."""
    def canonical_id(value):
        return isinstance(value, str) and ID.fullmatch(value) is not None

    invalid = 'Unverified Modrinth creator membership in reviewed projection'
    if (not isinstance(projects, list) or not isinstance(memberships, list)
            or len(memberships) > len(projects) * 100):
        raise ValueError(invalid)
    allowed = set(approved_project_ids)
    project_index = {}
    for project in projects:
        ident = project.get('id') if isinstance(project, dict) else None
        if not canonical_id(ident) or ident not in allowed or ident in project_index:
            raise ValueError(invalid)
        project_index[ident] = project

    seen = set()
    for row in memberships:
        if not isinstance(row, dict):
            raise ValueError(invalid)
        account, project_id, team = (row.get(k) for k in ('id', 'project_id', 'team_id'))
        if not all(canonical_id(v) for v in (account, project_id, team)):
            raise ValueError(invalid)
        project = project_index.get(project_id)
        if (project is None or project.get('team') != team
                or project.get('source_url_api') != f'{ORIGIN}/project/{project_id}'
                or row.get('source_url_api') != f'{ORIGIN}/team/{team}/members'
                or row.get('profile_url') != f'https://modrinth.com/user/{account}'
                or not isinstance(row.get('observed_at'), str)
                or row['observed_at'] != project.get('observed_at')
                or type(row.get('observed_unix')) is not int
                or type(project.get('observed_unix')) is not int
                or row['observed_unix'] != project['observed_unix']):
            raise ValueError(invalid)
        key = (project_id, account)
        if key in seen:
            raise ValueError('Duplicate Modrinth creator membership in reviewed projection')
        seen.add(key)
    return memberships


root = Path(__file__).resolve().parents[1]
data = root / 'data'
a = json.loads((data / 'bethesda-seed.json').read_text(encoding='utf-8'))
b = json.loads((data / 'loot-oblivion-seed.json').read_text(encoding='utf-8'))
bundle = {'schema': 'athena-reviewed-observations-v1', 'scope': 'Partial reviewed source observations; no game-tested compatibility. LOOT conditions NOT evaluated.', 'games': {}, 'sources': {}, 'entities': [], 'observations': []}
for src in (a,b):
    for section in ('games','sources'):
        for key,value in src[section].items():
            if key in bundle[section] and bundle[section][key] != value: raise ValueError('Conflicting '+key)
            bundle[section][key]=value
    for section in ('entities','observations'): bundle[section].extend(src[section])
bundle['games']['minecraft-java']='Minecraft Java Edition'
bundle['sources']['modrinth-public-metadata']='https://docs.modrinth.com/api/'
live_path=data/'live/modrinth-current.json'
live=json.loads(live_path.read_text(encoding='utf-8')) if live_path.exists() else None
policy=json.loads((root/'config/modrinth-source-policy.json').read_text(encoding='utf-8')) if live else None
if live:
    if not all(policy.get(k) is True for k in ['enabled','allow_retain','allow_publish']): raise ValueError('Source publication policy withdrawn')
    if live['policy_revision']!=policy['revision']: raise ValueError('Source policy revision mismatch')
revision=live['policy_revision'] if live else 'reviewed-public-facts-2026-11-14'
bundle['source_policy_revisions']={'modrinth-public-metadata':revision}
projects=live['projects'] if live else json.loads((data/'modrinth-public-2026-11-14.json').read_text(encoding='utf-8'))
creator_memberships = (verified_creator_memberships(projects, live.get('creator_memberships'), check_policy(policy))
                       if live else [])
for r in projects:
    ident='modrinth:project:'+r['id']
    bundle['entities'].append({'id':ident,'game_id':'minecraft-java','kind':'mod','name':r['title']})
    for field in ('slug','team','organization','source_url','issues_url','wiki_url','license','published','updated','status','loaders','client_side','server_side','scope','observed_at'):
        if r[field] is None: continue
        bundle['observations'].append({'id':f"{ident}:{r['observed_unix']}:{field}",'entity_id':ident,'source_id':'modrinth-public-metadata','source_url':r['source_url_api'],'predicate':'provider_claim.'+field,'value':json.dumps(r[field],separators=(',',':'),ensure_ascii=False),'observed_unix':r['observed_unix'],'applicable_build':'unverified','mod_version':'unverified','completeness':'partial','policy_revision':revision})
if live:
    creator_entities={}
    for r in creator_memberships:
        ident='modrinth:creator:'+r['id']
        creator_entities.setdefault(ident,{'id':ident,'game_id':'minecraft-java','kind':'creator','name':r['username']})
        bundle['observations'].append({'id':f"{ident}:{r['project_id']}:{r['observed_unix']}:membership",'entity_id':ident,'source_id':'modrinth-public-metadata','source_url':r['source_url_api'],'predicate':'provider_claim.team_membership','value':json.dumps({k:r[k] for k in ('username','profile_url','team_id','project_id','role','scope')},separators=(',',':'),ensure_ascii=False),'observed_unix':r['observed_unix'],'applicable_build':'unverified','mod_version':'unverified','completeness':'partial','policy_revision':revision})
    bundle['entities'].extend(creator_entities.values())
admit_distributor_packs(bundle, root)
context_id='loot:oblivion:source-context'
context=json.loads((data/'loot-source-context.json').read_text(encoding='utf-8'))
template=b['observations'][0]
bundle['entities'].append({'id':context_id,'game_id':b['entities'][0]['game_id'],'kind':'guide','name':'LOOT source context, unevaluated'})
bundle['observations'].append({**template,'id':context_id+':'+str(template['observed_unix']),'entity_id':context_id,'predicate':'unevaluated_source_context','value':json.dumps(context,ensure_ascii=False,separators=(',',':'))})
health=json.loads((data/'github-health-reviewed.json').read_text(encoding='utf-8'))
bundle['sources']['github-reviewed-public-facts']='https://docs.github.com/en/site-policy/github-terms/github-terms-of-service'
bundle['source_policy_revisions']['github-reviewed-public-facts']=health['source_policy_revision']
bundle['observations'].extend(health['observations'])
admit_collection_packs(bundle,root)
for section in ('entities','observations'):
    rows=bundle[section]
    assert len({r['id'] for r in rows})==len(rows), 'Duplicate identities'
    rows.sort(key=lambda x:x['id'])
# This is generated, not hand-edited: preserve exact ordered JSON data while
# avoiding formatting-only bytes in snapshots, transfers and the build input.
(data/'reviewed-bundle.json').write_text(json.dumps(bundle,separators=(',',':'),ensure_ascii=False)+'\n',encoding='utf-8',newline='\n')
print({k:len(bundle[k]) for k in ('games','sources','entities','observations')})
