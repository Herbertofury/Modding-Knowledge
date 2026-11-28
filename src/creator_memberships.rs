//! Source-scoped reverse view of recorded public Modrinth team memberships.
//! Not a provider client, coverage guarantee, or claim of authorship.
use crate::{Observation, Result, Store, observation_from_row};
use rusqlite::params;
use serde::de::{self, Deserialize, Deserializer, IgnoredAny, MapAccess, Visitor};
use serde_json::{Value, json};
use std::{collections::BTreeSet, fmt};

const SOURCE: &str = "modrinth-public-metadata";
const PROJECT: &str = "modrinth:project:";
const CREATOR: &str = "modrinth:creator:";
const NOTE: &str = "Only recorded public Modrinth team memberships are represented. An empty view is unknown, not an absence of creators. Membership is not sole or complete authorship.";
const LIMIT: usize = 100;

fn stable_id(value: &str) -> bool {
    value.len() == 8 && value.bytes().all(|b| b.is_ascii_alphanumeric())
}

fn view(project: &str, reason: &str, members: Vec<Value>) -> Value {
    json!({
        "schema": 1, "project_id": project, "source_id": SOURCE,
        "coverage": if members.is_empty() { "unknown" } else { "partial" },
        "reason": reason, "coverage_note": NOTE, "members": members,
    })
}

#[derive(Default)]
struct Claim {
    project: Option<String>,
    team: Option<String>,
    account_url: Option<String>,
    username: Option<String>,
    role: Option<String>,
}

impl<'de> Deserialize<'de> for Claim {
    fn deserialize<D: Deserializer<'de>>(decoder: D) -> std::result::Result<Self, D::Error> {
        struct ReadClaim;
        impl<'de> Visitor<'de> for ReadClaim {
            type Value = Claim;
            fn expecting(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
                f.write_str("a Modrinth membership object")
            }
            fn visit_map<A: MapAccess<'de>>(
                self,
                mut map: A,
            ) -> std::result::Result<Claim, A::Error> {
                let mut out = Claim::default();
                while let Some(key) = map.next_key::<String>()? {
                    let field = match key.as_str() {
                        "project_id" => &mut out.project,
                        "team_id" => &mut out.team,
                        "profile_url" => &mut out.account_url,
                        "username" => &mut out.username,
                        "role" => &mut out.role,
                        _ => {
                            map.next_value::<IgnoredAny>()?;
                            continue;
                        }
                    };
                    if field.is_some() {
                        return Err(de::Error::custom("duplicate membership field"));
                    }
                    *field = Some(map.next_value::<String>()?);
                }
                Ok(out)
            }
        }
        decoder.deserialize_map(ReadClaim)
    }
}

fn member(row: &Observation, team: &str, project: &str) -> Option<Value> {
    let account = row
        .entity_id
        .strip_prefix(CREATOR)
        .filter(|id| stable_id(id))?;
    let profile = format!("https://modrinth.com/user/{account}");
    let claim: Claim = serde_json::from_str(&row.value).ok()?;
    if row.id
        != format!(
            "{}:{project}:{}:membership",
            row.entity_id, row.observed_unix
        )
        || row.source_url != format!("https://api.modrinth.com/v2/team/{team}/members")
        || row.completeness != "partial"
        || claim.project.as_deref() != Some(project)
        || claim.team.as_deref() != Some(team)
        || claim.account_url.as_deref() != Some(&profile)
    {
        return None;
    }
    let username = claim.username.filter(|name| {
        !name.is_empty()
            && name.len() <= 100
            && name
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-'))
    })?;
    let role = claim.role.filter(|name| {
        !name.trim().is_empty() && name.len() <= 100 && !name.chars().any(char::is_control)
    })?;
    Some(json!({
        "account_id": row.entity_id, "profile_url": profile, "username": username, "role": role,
        "team_id": team, "observation_id": row.id, "observed_unix": row.observed_unix,
        "source_url": row.source_url, "policy_revision": row.policy_revision, "completeness": "partial",
    }))
}

impl Store {
    /// Read the exact project’s current recorded team and scoped membership
    /// observations from one consistent local snapshot. Takes no name or URL.
    pub fn modrinth_project_creators(&self, project_id: &str) -> Result<Value> {
        let project = project_id
            .strip_prefix(PROJECT)
            .filter(|id| stable_id(id))
            .ok_or("Expected exact modrinth:project:<8-character ID>")?;
        let project_url = format!("https://api.modrinth.com/v2/project/{project}");
        let tx = self.db.unchecked_transaction()?;
        let mut team_query = tx.prepare(concat!(
            "SELECT o.id,o.entity_id,o.source_id,o.source_url,o.predicate,o.value,",
            "o.observed_unix,o.applicable_build,o.mod_version,o.completeness,o.policy_revision ",
            "FROM observations o JOIN sources s ON s.id=o.source_id ",
            "JOIN entities e ON e.id=o.entity_id ",
            "WHERE o.entity_id=?1 AND o.source_id=?2 AND o.predicate='provider_claim.team' ",
            "AND e.kind='mod' AND e.game_id='minecraft-java' ",
            "AND s.can_retain=1 AND s.can_publish=1 AND o.policy_revision=s.policy_revision ",
            "ORDER BY o.observed_unix DESC,o.id LIMIT 2"
        ))?;
        let teams = team_query
            .query_map(params![project_id, SOURCE], observation_from_row)?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        let Some(team_observation) = teams.first().filter(|first| {
            first.id == format!("{project_id}:{}:team", first.observed_unix)
                && first.source_url == project_url
                && first.completeness == "partial"
                && teams
                    .get(1)
                    .is_none_or(|other| other.observed_unix < first.observed_unix)
        }) else {
            return Ok(view(
                project_id,
                "no_unambiguous_recorded_project_team",
                vec![],
            ));
        };
        let Some(team) = serde_json::from_str::<String>(&team_observation.value)
            .ok()
            .filter(|id| stable_id(id))
        else {
            return Ok(view(
                project_id,
                "no_unambiguous_recorded_project_team",
                vec![],
            ));
        };

        // Bound the existing index's creator-ID range and the requested JSON
        // project before applying the row cap. SQLite extracts a candidate key;
        // Rust checks the decoded fields and provenance before returning a row.
        let mut members_query = tx.prepare(concat!(
            "SELECT o.id,o.entity_id,o.source_id,o.source_url,o.predicate,o.value,",
            "o.observed_unix,o.applicable_build,o.mod_version,o.completeness,o.policy_revision ",
            "FROM observations o JOIN sources s ON s.id=o.source_id ",
            "JOIN entities e ON e.id=o.entity_id ",
            "WHERE o.entity_id >= 'modrinth:creator:' AND o.entity_id < 'modrinth:creator;' ",
            "AND o.source_id=?1 AND o.predicate='provider_claim.team_membership' ",
            "AND e.kind='creator' AND e.game_id='minecraft-java' AND o.observed_unix=?2 ",
            "AND s.can_retain=1 AND s.can_publish=1 AND o.policy_revision=s.policy_revision ",
            "AND json_extract(CASE WHEN length(CAST(o.value AS BLOB))<=65536 AND json_valid(o.value) ",
            "THEN o.value ELSE '{}' END,'$.project_id')=?3 ORDER BY o.entity_id,o.id LIMIT ?4"
        ))?;
        let mut rows = members_query.query_map(
            params![
                SOURCE,
                team_observation.observed_unix,
                project,
                LIMIT as i64 + 1
            ],
            observation_from_row,
        )?;
        let mut seen = BTreeSet::new();
        let mut evidence = Vec::new();
        for row in &mut rows {
            let record = row?;
            let Some(claim) = member(&record, &team, project) else {
                return Ok(view(
                    project_id,
                    "ambiguous_recorded_membership_evidence",
                    vec![],
                ));
            };
            if evidence.len() == LIMIT || !seen.insert(record.entity_id) {
                return Ok(view(
                    project_id,
                    "ambiguous_recorded_membership_evidence",
                    vec![],
                ));
            }
            evidence.push(claim);
        }
        let reason = if evidence.is_empty() {
            "no_recorded_membership_evidence"
        } else {
            "recorded_team_memberships"
        };
        Ok(view(project_id, reason, evidence))
    }
}
