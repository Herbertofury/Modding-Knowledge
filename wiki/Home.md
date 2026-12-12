# Modding Knowledge wiki

[Database and downloads](../README.md) · [Coverage](Coverage.md) · [Rules](Rules.md) · [Storage/API](../docs/storage-api.md) · [Sources](../SOURCES.md) · [Refresh/migration](../docs/migration-refresh.md)

This repository is the shared home for structured creator/mod/tool/troubleshooting knowledge. Athena is a consumer, not the sole storage location. Read database observations together with their source, game/runtime, mod version, date, completeness and conditions.

## Start here

1. Download the populated snapshot or build it with the native Rust importer.
2. Verify its digest, integrity and schema before using it.
3. Keep provider claims distinct from independently tested behavior.
4. Preserve the previous snapshot when an update fails.

### Read a mod's health evidence

Run `cargo run --locked --bin query_health -- --json --help` for the exact inputs. Reports retain their source and time scope; `unknown` does not mean compatible. With `--json`, use exit 2 to correct input and exit 1 to check a database, evidence limit or output failure. See the [read-only command and test contract](https://github.com/Herbertofury/Modding-Knowledge/blob/main/docs/mod-health-query.md#consumer).

This wiki source is version-controlled with the data. It does not claim GitHub's separate live Wiki has been synchronized.
