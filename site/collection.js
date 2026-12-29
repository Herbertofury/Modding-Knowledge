"use strict";
const $=id=>document.getElementById(id), data=JSON.parse($('collection-data').textContent);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const safe=s=>{try{const u=new URL(s);return u.protocol==='https:'?u.href:''}catch{return ''}};
const link=(u,label)=>safe(u)?'<a href="'+esc(safe(u))+'" target="_blank" rel="noopener noreferrer">'+esc(label||u)+'</a>':'';
const num=new Intl.NumberFormat(),fmt=x=>x==null?'Unknown':num.format(x),date=x=>x?new Date(x*1000).toISOString().slice(0,10):'Unknown';
const key='modding-knowledge-favorites-v1:'+data.game_id, index=new Map(),entities=new Map();
let profile={favorites:[],theme:'dark'};try{const p=JSON.parse(localStorage.getItem(key)||'null');if(p&&Array.isArray(p.favorites))profile=p}catch{}
function save(){try{localStorage.setItem(key,JSON.stringify(profile))}catch{}}
document.body.classList.toggle('light',profile.theme==='light');
function parse(v){try{return JSON.parse(v)}catch{return v}}
function projected(r){
 let summary='',category='',patches=new Set(),versions=new Set(),source=null,stars=null,rating=null,reviews=null,downloads=null,latest=0;
 const metrics={stars:null,rating:null,reviews:null,downloads:null};
 const sorted=[...r.observations].sort((a,b)=>b.observed_unix-a.observed_unix||a.id.localeCompare(b.id));
 for(const o of sorted){
  latest=Math.max(latest,o.observed_unix);source??=o.source_url;
  if(o.applicable_build&&!/^(?:unverified|unknown|not evaluated)$/i.test(o.applicable_build))patches.add(o.applicable_build);
  if(o.mod_version&&!/^(?:unverified|unknown|not evaluated)$/i.test(o.mod_version))versions.add(o.mod_version);
  const v=parse(o.value);
  if(v&&typeof v==='object'&&!Array.isArray(v)){
   summary||=typeof v.summary==='string'?v.summary:typeof v.description==='string'?v.description:typeof v.what==='string'?v.what:typeof v.notes==='string'?v.notes:'';
   category||=typeof v.category==='string'?v.category:'';
   for(const [m,k] of [['stars','github_stars'],['rating','rating'],['reviews','review_count'],['downloads','downloads']])if(metrics[m]===null&&Number.isFinite(v[k])&&v[k]>=0&&o.source_url)metrics[m]=v[k];
  } else if(typeof v==='string'&&/summary|description|purpose/.test(o.predicate))summary||=v;
 }
 return {summary,category,patches:[...patches],versions:[...versions],source,latest,...metrics}
}
for(const r of data.entities){const p=projected(r);entities.set(r.id,r);index.set(r.id,{...p,text:[r.name,r.kind,r.id,p.category,data.game_names[r.game_id],...r.observations.flatMap(o=>[o.predicate,o.value,o.source_url,o.applicable_build,o.mod_version,o.completeness])].join(' ').toLowerCase()})}
const unique=a=>[...new Set(a)].filter(Boolean).sort((a,b)=>a.localeCompare(b));
function options(el,values){el.innerHTML='<option value="">All</option>'+values.map(x=>'<option>'+esc(x)+'</option>').join('')}
options($('edition'),Object.keys(data.game_names));for(const o of $('edition').options||[]){if(o.value)o.textContent=data.game_names[o.value]}options($('kind'),unique(data.entities.map(r=>r.kind)));options($('category'),unique([...index.values()].map(p=>p.category)));options($('patch'),unique([...index.values()].flatMap(p=>p.patches)));
const favorite=r=>profile.favorites.includes(r.id),metricSort=(a,b,k)=>{const x=index.get(a.id)[k],y=index.get(b.id)[k];return x==null?y==null?0:1:y==null?-1:y-x};
function select(){let query=$('query').value.trim().toLowerCase().split(/\s+/).filter(Boolean),kind=$('kind').value,edition=$('edition').value,cat=$('category').value,patch=$('patch').value,sort=$('sort').value,favOnly=$('favorites').checked;
return data.entities.filter(r=>{const p=index.get(r.id);return(!edition||r.game_id===edition)&&(!kind||r.kind===kind)&&(!cat||p.category===cat)&&(!patch||p.patches.includes(patch))&&(!favOnly||favorite(r))&&query.every(t=>p.text.includes(t))}).sort((a,b)=>(sort==='name'?0:metricSort(a,b,sort))||a.name.localeCompare(b.name)||a.id.localeCompare(b.id))}
const rowCache=new Map();function row(r){const p=index.get(r.id),f=favorite(r),k=r.id+':'+f;let h=rowCache.get(k);if(h)return h;
h='<tr><td><button class="titlebutton" data-open="'+esc(r.id)+'">'+esc(r.name)+'</button><button class="fav" data-fav="'+esc(r.id)+'" aria-label="'+(f?'Remove from':'Add to')+' favorites">'+(f?'★':'☆')+'</button><div class="status">'+esc(r.id)+'</div></td><td><span class="tag">'+esc(r.kind)+'</span> '+esc(p.category)+'<div class="status">'+esc(data.game_names[r.game_id])+'</div>'+'</td><td>'+esc(p.versions.join(', ')||'Unknown')+'<div class="status">'+esc(p.patches.join(', ')||'Build unverified')+'</div></td><td>'+esc(p.summary.length>150?p.summary.slice(0,150)+'…':p.summary||'Open source evidence')+'</td><td>'+fmt(p.stars)+' / '+fmt(p.rating)+'<div class="status">Stars / rating</div></td><td>'+fmt(p.downloads)+'<div class="status">'+fmt(p.reviews)+' reviews</div></td><td>'+r.observations.length+'<div class="status">'+date(p.latest)+'</div>'+link(p.source,'Source')+'</td></tr>';rowCache.set(k,h);return h}
function render(){const rows=select();$('count').textContent=fmt(rows.length)+' of '+fmt(data.entities.length)+' entities · no hidden rows';$('rows').innerHTML=rows.map(row).join('')||'<tr><td class="empty" colspan="7">No matching records. Clear filters.</td></tr>'}
function detail(id){const r=entities.get(id);if(!r)return;const p=index.get(id);$('dialog-title').textContent=r.name;$('dialog-body').innerHTML='<p>'+esc(r.id)+' · '+esc(r.kind)+' · '+date(p.latest)+'</p><p>'+esc(p.summary)+'</p><div class="notice">Every claim below retains its own source, version/build, date and completeness. Source-reported facts are not independent compatibility tests.</div>'+[...r.observations].sort((a,b)=>b.observed_unix-a.observed_unix||a.id.localeCompare(b.id)).map(o=>'<details class="evidence" open><summary>'+esc(o.predicate)+' · '+date(o.observed_unix)+' · '+esc(o.completeness)+'</summary><small>Version '+esc(o.mod_version)+' · build '+esc(o.applicable_build)+' · '+esc(o.source_id)+'</small><pre>'+esc(JSON.stringify(parse(o.value),null,2))+'</pre>'+link(o.source_url,'Open original source')+'<small>'+esc(o.id)+'</small></details>').join('');$('dialog').showModal()}
document.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.open)detail(b.dataset.open);if(b.dataset.fav){const id=b.dataset.fav;profile.favorites=profile.favorites.includes(id)?profile.favorites.filter(x=>x!==id):[...profile.favorites,id];save();render()}});
for(const id of ['query','edition','kind','category','patch','sort','favorites'])$(id).addEventListener(id==='query'?'input':'change',render);
$('reset').onclick=()=>{for(const k of ['query','edition','kind','category','patch'])$(k).value='';$('sort').value='latest';$('favorites').checked=false;render()};$('theme').onclick=()=>{profile.theme=profile.theme==='light'?'dark':'light';document.body.classList.toggle('light',profile.theme==='light');save()};$('close').onclick=()=>$('dialog').close();document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&!$('dialog').open){e.preventDefault();$('query').focus();$('query').select()}});
render();
