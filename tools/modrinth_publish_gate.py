"""Data-only guard for the trusted Modrinth producer's Pages handoff."""
import hashlib
import json
from pathlib import Path
import sys
import re
import datetime as dt
import urllib.request


def fingerprint(dataset):
    """Compare only substantive metadata; retain actual check timestamps in the source."""
    if dataset.get('schema') != 1:
        raise ValueError('Unexpected projection schema')
    content = {k:v for k,v in dataset.items() if k not in ('observed_at','projects','creator_memberships')}
    def normalized(rows, key):
        records = [{k:v for k,v in row.items() if k not in ('observed_at','observed_unix')} for row in rows]
        keys = [key(r) for r in records]
        if len(set(keys)) != len(keys): raise ValueError('Duplicate source identity')
        return sorted(records, key=key)
    content['projects'] = normalized(dataset['projects'], lambda r:r['id'])
    content['creator_memberships'] = normalized(dataset['creator_memberships'], lambda r:(r['project_id'],r['id']))
    return hashlib.sha256(json.dumps(content,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def changed(previous, current, receipt):
    if receipt.get('outcome') != 'success': return False
    if receipt.get('dataset_sha256') != hashlib.sha256(current).hexdigest():
        raise ValueError('Refresh receipt mismatch')
    data=json.loads(current)
    if receipt.get('project_count') != len(data['projects']): raise ValueError('Refresh count mismatch')
    return fingerprint(json.loads(previous)) != fingerprint(data)


PUBLIC_MANIFEST='https://herbertofury.github.io/Modding-Knowledge/manifest.json'

def deployed_fingerprint(fetcher=None):
    """Read a small data-only hash from the canonical public manifest; never execute it."""
    try:
        if fetcher is None:
            req=urllib.request.Request(PUBLIC_MANIFEST,headers={'User-Agent':'Modding-Knowledge-Freshness/1.0','Accept':'application/json'})
            with urllib.request.urlopen(req,timeout=20) as res: raw=res.read(65537)
        else: raw=fetcher()
        if len(raw)>65536: return None
        h=json.loads(raw).get('modrinth_material_sha256')
        return h if isinstance(h,str) and re.fullmatch(r'[a-f0-9]{64}',h) else None
    except (ValueError,OSError,AttributeError,TypeError): return None


def should_publish(previous,current,receipt,published):
    if receipt.get('outcome')!='success': return False
    fresh=changed(previous,current,receipt)
    return fresh or published!=fingerprint(json.loads(current))


def validate_failure(previous,current,at_unix):
    """Source workflow exit must have a sanitized new failure receipt or active cooldown."""
    state=json.loads(current)
    if state.get('outcome') not in ('failed','rate_limited') or not isinstance(state.get('error_type'),str):
        raise ValueError('Source failed without a sanitized failure receipt')
    if state.get('last_good_retained') is not True: raise ValueError('No last-good source retained')
    attempt=dt.datetime.fromisoformat(state['last_attempt_at'].replace('Z','+00:00')).timestamp()
    active_cooldown=state.get('outcome')=='rate_limited' and type(state.get('retry_not_before_unix')) is int and state['retry_not_before_unix']>at_unix
    if current==previous and not active_cooldown: raise ValueError('Unexpected source crash; unchanged failure receipt')
    if current!=previous and not 0<=at_unix-attempt<1800: raise ValueError('Stale failure receipt')
    return True


if __name__ == '__main__':
    args=sys.argv[1:]
    if len(args)==2 and args[0]=='--fingerprint': print(fingerprint(json.loads(Path(args[1]).read_bytes())))
    elif len(args)==3 and args[0]=='--failure': validate_failure(Path(args[1]).read_bytes(),Path(args[2]).read_bytes(),dt.datetime.now(dt.timezone.utc).timestamp())
    elif len(args)==3:
        previous,current,status=map(Path,args); a,b=previous.read_bytes(),current.read_bytes();r=json.loads(status.read_bytes())
        print(str(should_publish(a,b,r,deployed_fingerprint())).lower())
    else: raise SystemExit('previous/current/receipt, --fingerprint dataset, or --failure previous/current receipt required')
