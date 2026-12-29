# Unified collection maintenance
The per-game HTML and search database are derived from one exact reviewed native bundle; no separate hand-maintained HTML databases. Each original fact and source date is preserved. Entity identities are provider-qualified and never merged by display name; conflicting IDs fail closed. Historical versions stay scoped to the recorded patch/build and no independent test is inferred.

## Daily radar input
Create a JSON array of individually reviewed factual records, including id, game_id, kind, name, summary, category, canonical HTTPS source_url, observed_at (ISO date/time) or observed_unix, mod_version/version and applicable_build/game_patch, dependencies, source release date, completeness and caveats. Unknown rating/download/benchmark fields are null. Remove all private/account notes and restricted payloads. Use source URLs without tracking/query/fragment; preserve release file ID/date in value. No bulk provider extraction or catalog replication under this manual review scope.

Use the source pack adapter and explicit pin:
- python tools/prepare_collection_pack.py minecraft-java reviewed-records.json minecraft-java-radar.json
- python tools/build_reviewed_bundle.py
- python -m unittest discover -s tests -v
- cargo run --locked --example seed_reviewed_bundle -- new-snapshot.sqlite
- python tools/validate_snapshot.py new-snapshot.sqlite
- python tools/build_game_collections.py fresh-site-dist
- node tools/test_collection_site.cjs fresh-site-dist
- node tools/test_collection_browser.mjs fresh-site-dist (Playwright installed and browser available)

The adapter appends new unique observation IDs, exact replay deduplicates. Never replace an unchanged game pack with a subset. Each publication policy file explicitly pins reviewed pack bytes, game scope and allowed source hosts. Verify the diff for private data, mutation of old observations, source conflicts and exact generated bundle. Atomic expected-head nonforce Git commits only; reconcile from current main on conflict. Do not add original private documents to this public repo.

## Search engine
Static browser-native indexed search uses the entire source-attributed evidence corpus and displays all matching rows, with keyboard, filters and local favorites. Per-game derived SQLite adds FTS5 trigram indexes; short/wildcard queries should use literal INSTR fallback; verify indexed candidates against exact normalized text. Primary native shared database remains original Rust/rusqlite schema with exact validator. No claim of universal fastest language. Compare complete matched workloads before any native or WASM port.

## Retirement
Keep original documents and sheets (especially private user work), prove exact recovery and cross-format coverage before designating superseded copies. Retire by archive/index pointers, not permanent deletion or public redistribution of private data. Record each source's coverage gaps and do not imply a partial game collection is exhaustive. The user-facing link is the same living game page; daily tasks keep evidence current.
