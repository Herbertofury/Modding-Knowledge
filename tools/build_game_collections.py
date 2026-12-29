"""Generate offline standalone game collections, source JSON and indexed derived databases.
Only the canonical reviewed native bundle is a source. No external reads."""
import collections, gzip, hashlib, html, json, pathlib, sqlite3, shutil, sys
ROOT=pathlib.Path(__file__).resolve().parents[1]
def require(ok,message):
    if not ok:raise ValueError(message)
def escape(s):return html.escape(str(s),quote=True)
def embedded(d):return json.dumps(d,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
def page(title,body,style,js=None,data=None):
    code='' if js is None else '<script id="collection-data" type="application/json">'+embedded(data)+'</script><script>'+js+'</script>'
    return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="dark light"><title>'+escape(title)+'</title><style>'+style+'</style></head><body>'+body+code+'</body></html>'
def head(base,tail=''):
    return '<header><a href="'+base+'" class="logo" aria-label="Modding Knowledge home">MK</a><div class="brand">MODDING KNOWLEDGE<small>Source-led game intelligence</small></div><a class="push" href="https://github.com/Herbertofury/Modding-Knowledge">GitHub repository ↗</a>'+tail+'</header>'
def db(path,data):
    c=sqlite3.connect(path)
    c.executescript((ROOT/'src/schema.sql').read_text())
    c.executemany('INSERT INTO games VALUES (?,?)',data['game_names'].items())
    for sid,s in data['sources'].items():c.execute('INSERT INTO sources VALUES(?,?,?,?,?)',(sid,s['policy_url'],1,1,s['revision']))
    for r in data['entities']:
        c.execute('insert into entities values(?,?,?,?)',(r['id'],r['game_id'],r['kind'],r['name']))
        for o in r['observations']:c.execute('insert into observations values(?,?,?,?,?,?,?,?,?,?,?)',tuple(o[k] for k in ('id','entity_id','source_id','source_url','predicate','value','observed_unix','applicable_build','mod_version','completeness','policy_revision')))
    c.executescript('CREATE INDEX collection_kind_name ON entities(kind,name); CREATE INDEX collection_obs_build ON observations(applicable_build,mod_version); CREATE TABLE search_documents(entity_id TEXT PRIMARY KEY REFERENCES entities(id),search_text TEXT NOT NULL);')
    c.executemany('INSERT INTO search_documents VALUES(?,?)',((r['id'],' '.join([r['id'],r['name'],r['kind']]+[str(o[k]) for o in r['observations'] for k in ('predicate','value','source_url','applicable_build','mod_version','completeness')]).lower()) for r in data['entities']))
    c.execute("CREATE VIRTUAL TABLE search_trigram USING fts5(search_text,content='search_documents',content_rowid='rowid',tokenize='trigram',detail=none)")
    c.execute("INSERT INTO search_trigram(search_trigram) VALUES('rebuild')")
    c.execute("INSERT INTO search_trigram(search_trigram) VALUES('integrity-check')")
    c.commit()
    require(c.execute('pragma integrity_check').fetchall()==[('ok',)],'integrity')
    require(c.execute('pragma foreign_key_check').fetchall()==[],'FK')
    require(c.execute('select count(*) from observations').fetchone()[0]==sum(len(r['observations']) for r in data['entities']),'facts missing')
    require(c.execute('select count(*) from search_documents').fetchone()[0]==len(data['entities']),'index missing')
    c.close()
def build(bundle,out):
    style=(ROOT/'site/style.css').read_text();js=(ROOT/'site/collection.js').read_text();out.mkdir(parents=True,exist_ok=True)
    groups=collections.defaultdict(list);entities={}
    for e in bundle['entities']:
        require(e['id'] not in entities,'duplicate entity')
        entities[e['id']]=dict(e,observations=[]);groups[e['game_id']].append(entities[e['id']])
    seen=set()
    for o in bundle['observations']:
        require(o['id'] not in seen and o['entity_id'] in entities,'duplicate/orphan')
        seen.add(o['id']);entities[o['entity_id']]['observations'].append(o)
    cards=[];manifest=[]
    aliases={'minecraft-bedrock':'minecraft-java','minecraft-family':'minecraft-java','skyrim-vr':'skyrim-se','fallout4-vr':'fallout4','oblivion-family':'oblivion','oblivion-remastered':'oblivion'}
    page_names={'minecraft-java':'Minecraft','skyrim-se':'Skyrim','fallout4':'Fallout 4','oblivion':'Oblivion'}
    priority=['minecraft-java','skyrim-se','sims4','cyberpunk2077','fallout4']
    for gid,name in sorted(bundle['games'].items(),key=lambda g:(priority.index(g[0]) if g[0] in priority else len(priority),g[1])):
        if gid in aliases:continue
        require(gid.replace('-','').isalnum(),'unsafe game id')
        game_names={k:v for k,v in bundle['games'].items() if k==gid or aliases.get(k)==gid}
        name=page_names.get(gid,name)
        records=sorted([r for key in game_names for r in groups.get(key,[])],key=lambda r:(r['name'].casefold(),r['id']))
        sids={o['source_id'] for r in records for o in r['observations']}
        data={'schema':'modding-knowledge-collection-v1','game_id':gid,'name':name,'game_names':game_names,'sources':{sid:{'policy_url':bundle['sources'][sid],'revision':bundle.get('source_policy_revisions',{}).get(sid,'reviewed-public-facts-2026-11-14')} for sid in sorted(sids)},'entities':records}
        n=len(records);m=sum(len(r['observations']) for r in records);g=out/'games'/gid;g.mkdir(parents=True,exist_ok=True)
        (g/'catalog.json').write_text(json.dumps(data,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf-8')
        b=head('../../','<button id="theme">Light / dark</button>')+'<main><section class="hero"><div><div class="eyebrow">One game · one maintained collection</div><h1>'+escape(name)+'</h1><p>Mods, tools, guides and source-attributed compatibility evidence. Every version, requirement and warning preserves its own provenance. Unknown is not a negative score.</p><div class="buttons"><a href="catalog.json">Export full JSON ↗</a> · <a href="search.sqlite">Indexed SQLite ↗</a> · <a href="../../modding-knowledge.sqlite.gz">Shared native database ↗</a></div></div><div class="stats"><div class="stat"><b>'+str(n)+'</b><small>Entities</small></div><div class="stat"><b>'+str(m)+'</b><small>Observations</small></div><div class="stat"><b>'+str(len(sids))+'</b><small>Source scopes</small></div></div></section><div class="notice">Reviewed public evidence, not a complete mod directory or independent game-tested verdict. Conditional LOOT records are not evaluated compatibility. Ratings and adoption are source-specific; missing metrics remain unknown.</div><div class="controls"><label class="search">Search all source evidence <input id="query" type="search" placeholder="Name, mod version, loader, dependency, source…"><small class="keyhint">Ctrl / Cmd + K</small></label><label>Edition / namespace<select id="edition"></select></label><label>Entity type<select id="kind"></select></label><label>Category<select id="category"></select></label><label>Game build<select id="patch"></select></label><label>Sort by<select id="sort"><option value="latest">Latest evidence</option><option value="name">Name A–Z</option><option value="stars">GitHub stars</option><option value="downloads">Downloads</option><option value="rating">Rating</option><option value="reviews">Review count</option></select></label><label>My favorites <input id="favorites" type="checkbox"></label><button id="reset">Reset filters</button></div><div id="count" class="count" role="status"></div><div class="tablewrap" tabindex="0" role="region" aria-label="Full game collection"><table><thead><tr><th>Name / stable identity</th><th>Type / category</th><th>Version / build</th><th>Summary</th><th>Stars / rating</th><th>Downloads / reviews</th><th>Source evidence</th></tr></thead><tbody id="rows"></tbody></table></div></main><dialog id="dialog" class="details"><div class="dialoghead"><h2 id="dialog-title"></h2><button id="close">Close</button></div><div id="dialog-body" class="dialogbody"></div></dialog><footer>Offline-capable HTML · no trackers or accounts · user favorites stay in this browser</footer>'
        (g/'index.html').write_text(page(name+' | Modding Knowledge',b,style,js,data),encoding='utf-8')
        db(g/'search.sqlite',data)
        cards.append('<a class="gamecard" href="games/'+gid+'/"><span class="tag">Reviewed collection</span><h2>'+escape(name)+'</h2><span class="num">'+str(n)+' entities · '+str(m)+' observations</span><span class="status">'+str(len(sids))+' source scopes · Open explorer →</span></a>')
        manifest.append({'game_id':gid,'name':name,'game_names':game_names,'entities':n,'observations':m,'source_scopes':len(sids),'files':{f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(g.iterdir()) if f.is_file()}})
    require(sum(m['entities'] for m in manifest)==len(bundle['entities']),'entity reconciliation')
    require(sum(m['observations'] for m in manifest)==len(bundle['observations']),'observation reconciliation')
    home=head('./')+'<main><section class="hero"><div><div class="eyebrow">The unified mod research library</div><h1>One game. <span>One collection.</span></h1><p>Search verified public mod, tool, creator and compatibility research from a single source of truth. Each game has its own fast explorer, source evidence and portable database.</p><div class="buttons"><a href="modding-knowledge.sqlite.gz">Download native shared SQLite ↗</a> · <a href="manifest.json">Coverage & checksums ↗</a></div></div><div class="stats"><div class="stat"><b>'+str(len(manifest))+'</b><small>Game collections</small></div><div class="stat"><b>'+str(len(bundle['entities']))+'</b><small>Entities</small></div><div class="stat"><b>'+str(len(bundle['observations']))+'</b><small>Observations</small></div></div></section><div class="gamegrid">'+''.join(cards)+'</div><div class="notice">Coverage is additive and incomplete. Edition-specific evidence stays separate within a game collection rather than assuming cross-edition compatibility. Every collection includes its own downloadable HTML, JSON and indexed SQLite. The shared native database retains the original storage/API contract.</div></main><footer>Public reviewed data only · no private accounts, paid assets, credentials or personal mod profiles</footer>'
    for alias,target in aliases.items():
        if alias not in bundle['games']:continue
        a=out/'games'/alias;a.mkdir(parents=True,exist_ok=True)
        (a/'index.html').write_text('<!doctype html><meta charset="utf-8"><title>Collection moved</title><p>One unified game collection: <a href="../'+target+'/">open the current collection</a>.</p>',encoding='utf-8')
    (out/'index.html').write_text(page('Modding Knowledge',home,style),encoding='utf-8')
    (out/'manifest.json').write_text(json.dumps({'schema':1,'games':manifest,'entities':len(bundle['entities']),'observations':len(bundle['observations'])},indent=2)+'\n')
    (out/'.nojekyll').write_text('')
    return manifest
if __name__=='__main__':
    b=json.loads((ROOT/'data/reviewed-bundle.json').read_text())
    out=pathlib.Path(sys.argv[1] if len(sys.argv)>1 else ROOT/'site-dist')
    if out.exists():raise SystemExit('Choose a fresh output directory; no overwrite')
    print(json.dumps(build(b,out),ensure_ascii=False))
