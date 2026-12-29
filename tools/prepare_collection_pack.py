"""Convert reviewed manual records into native source-attributed pack. No network.
Use only source-proven factual metadata the owner authorized. Do not use for bulk provider extraction.
The separate pin policy is reviewed in the repository, not supplied by records."""
import datetime as dt, hashlib, json, re, sys
from pathlib import Path
from urllib.parse import urlsplit
from admit_collection_packs import canonical_url, PRIVATE, strict
ROOT=Path(__file__).resolve().parents[1]
POLICY='manual-reviewed-public-facts-2026-12-29'
GAME_NAMES={'minecraft-java':'Minecraft Java Edition','skyrim-se':'Skyrim Special Edition','sims4':'The Sims 4','fallout4':'Fallout 4','cyberpunk2077':'Cyberpunk 2077','sims3':'The Sims 3','oblivion':'Oblivion','skyrim-vr':'Skyrim VR','fallout4-vr':'Fallout 4 VR','oblivion-remastered':'Oblivion Remastered'}
def stable(s):return hashlib.sha256(s.encode()).hexdigest()[:20]
def hostpolicy(host):
    if host=='github.com':return 'https://docs.github.com/en/site-policy/github-terms/github-terms-of-service'
    return 'https://'+host+'/'
def convert(gid,records,scope,old=None):
    entities={};obs={};sources={};revisions={}
    if old:
        entities={e['id']:e for e in old['entities']};obs={o['id']:o for o in old['observations']};sources=dict(old['sources']);revisions=dict(old['source_policy_revisions'])
    for r in records:
        id=r['id'];url=r['source_url'];kind=r.get('kind','mod')
        if r.get('game_id',gid)!=gid or not canonical_url(url):raise ValueError('Invalid source identity '+id)
        e={'id':id,'game_id':gid,'kind':kind,'name':r['name']}
        if id in entities and entities[id]!=e:raise ValueError('Entity mismatch '+id)
        entities[id]=e
        host=urlsplit(url).hostname;sid='manual-facts-'+host.replace('.','-');sources[sid]=hostpolicy(host);revisions[sid]=POLICY
        d=r.get('observed_at') or r.get('observed_date')
        unix=r.get('observed_unix')
        if unix is None:
            if not d:raise ValueError('Missing actual observation date')
            unix=int(dt.datetime.fromisoformat(d.replace('Z','+00:00')).replace(tzinfo=dt.timezone.utc).timestamp())
        val={k:v for k,v in r.items() if k not in {'id','game_id','kind','name','source_url','observed_unix'}}
        # Keep null unknowns, exact historical notes and original references.
        version=r.get('mod_version',r.get('version')) or 'unverified'
        build=r.get('applicable_build',r.get('game_patch')) or 'unverified'
        if not isinstance(version,str):version=json.dumps(version,ensure_ascii=False)
        if not isinstance(build,str):build=json.dumps(build,ensure_ascii=False)
        value=json.dumps(val,ensure_ascii=False,sort_keys=True,separators=(',',':'))
        key=id+':collection:'+stable(str(unix)+'|'+url+'|'+value)
        ob={'id':key,'entity_id':id,'source_id':sid,'source_url':url,'predicate':'collection_summary','value':value,'observed_unix':unix,'applicable_build':build,'mod_version':version,'completeness':r.get('completeness','partial'),'policy_revision':POLICY}
        obs[key]=ob
    return {'schema':'athena-reviewed-observations-v1','scope':scope,'games':{gid:GAME_NAMES[gid]},'sources':sources,'source_policy_revisions':revisions,'entities':sorted(entities.values(),key=lambda x:x['id']),'observations':sorted(obs.values(),key=lambda x:x['id'])}
def pin(pack,path,root=ROOT):
    raw=(json.dumps(pack,indent=2,ensure_ascii=False)+'\n').encode()
    if PRIVATE.search(raw.decode()):raise ValueError('Private content in public projection')
    path.write_bytes(raw)
    config=root/'config/collection-packs.json'
    d=strict(config.read_text()) if config.exists() else {'schema':1,'packs':{}}
    grants={}
    for sid,url in pack['sources'].items():
        hosts=sorted({urlsplit(o['source_url']).hostname for o in pack['observations'] if o['source_id']==sid})
        if not hosts:raise ValueError('Unused source policy')
        grants[sid]={'policy_url':url,'revision':pack['source_policy_revisions'][sid],'hosts':hosts,'allow_retain':True,'allow_publish':True,'scope':'Owner-reviewed manually authored factual observations and direct public source references only; no provider bulk extraction or private data'}
    d['packs'][path.name]={'sha256_lf':hashlib.sha256(raw).hexdigest(),'games':sorted(pack['games']),'sources':grants}
    config.write_text(json.dumps(d,indent=2,ensure_ascii=False,sort_keys=True)+'\n')
def main():
    if len(sys.argv)!=4:raise SystemExit('Usage: prepare_collection_pack.py game-id records.json pack-name.json')
    gid,f,name=sys.argv[1:]
    if not re.fullmatch(r'[a-z0-9-]+\.json',name):raise SystemExit('Bad pack filename')
    src=strict(Path(f).read_text());rows=src['records'] if isinstance(src,dict) else src
    path=ROOT/'data/collections'/name
    p=convert(gid,rows,'Manually reviewed public factual observations. Partial source coverage; not independently game-tested.',strict(path.read_text()) if path.exists() else None)
    pin(p,path);print(len(p['entities']),len(p['observations']),path)
if __name__=='__main__':main()
