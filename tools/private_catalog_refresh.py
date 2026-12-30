"""Single-writer, offline private CSV refresh primitive; deliberately no publisher or OAuth.
Rows must have stable explicit row_id values. Keep source and state outside the repository.
A future authenticated source adapter must provide complete snapshots, then reuse this contract.
"""
import csv
import hashlib
import json
import re
from pathlib import Path
from refresh_modrinth import atomically_write

REPO=Path(__file__).resolve().parents[1]
FIELDS=("row_id","title","summary")
ID=re.compile(r"[A-Za-z0-9_-]{1,128}\Z")

def digest(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def outside_repo(path):
    p=Path(path).resolve()
    if p==REPO or REPO in p.parents:
        raise ValueError("Private source/storage must be outside repository")
    return p

def refresh(source, state, source_id, observed_at):
    source,state=outside_repo(source),outside_repo(state)
    if not ID.fullmatch(source_id) or source==state:
        raise ValueError("Invalid source identity or aliasing paths")
    with source.open(newline="",encoding="utf-8-sig") as f:
        reader=csv.DictReader(f,strict=True)
        if tuple(reader.fieldnames or [])!=FIELDS:raise ValueError("Expected exact complete snapshot schema")
        rows={}
        for row in reader:
            if set(row)!=set(FIELDS) or any(not isinstance(v,str) for v in row.values()) or not ID.fullmatch(row["row_id"]) or not row["title"].strip():
                raise ValueError("Invalid or incomplete row")
            rid=row["row_id"]
            if rid in rows:raise ValueError("Duplicate row_id")
            rows[rid]=row
    old=json.loads(state.read_text(encoding="utf-8")) if state.exists() else {"schema":1,"visibility":"private","source_id":source_id,"current":{},"revisions":{}}
    if old.get("schema")!=1 or old.get("visibility")!="private" or old.get("source_id")!=source_id:raise ValueError("Mismatched private state")
    current,revisions={},dict(old["revisions"])
    for rid,row in sorted(rows.items()):
        eid=source_id+":"+rid
        rev=digest({"source_id":source_id,"row":row})
        current[eid]=rev
        if rev not in revisions:
            revisions[rev]={"entity_id":eid,"row":row,"observed_at":observed_at,"source_id":source_id,"visibility":"private"}
    # Full valid snapshot, stable order. No timestamp-only writes or duplicate history.
    if current==old["current"] and revisions==old["revisions"] and state.exists():return False
    value={"schema":1,"visibility":"private","source_id":source_id,"source_fingerprint":digest(current),"current":current,"revisions":revisions}
    atomically_write(state,value)
    return True
