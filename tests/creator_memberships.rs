use athena_mod_knowledge::{Observation, Store};
use serde_json::{Value, json};

const SOURCE: &str = "modrinth-public-metadata";
const ONE: &str = "Project1";
const TWO: &str = "Project2";
const TEAM: &str = "TeamId01";

fn store() -> Store {
    let store = Store::open(":memory:").unwrap();
    store
        .register_game("minecraft-java", "Minecraft Java")
        .unwrap();
    for id in [ONE, TWO] {
        store
            .register_entity(
                &format!("modrinth:project:{id}"),
                "minecraft-java",
                "mod",
                "Synthetic mod",
            )
            .unwrap();
    }
    for id in ["Account1", "Account2"] {
        register(&store, id);
    }
    for source in [SOURCE, "unrelated-fixture"] {
        store
            .set_source_policy(source, "https://example.org/policy", true, true, "v1")
            .unwrap();
    }
    store
}

fn register(store: &Store, id: &str) {
    store
        .register_entity(
            &format!("modrinth:creator:{id}"),
            "minecraft-java",
            "creator",
            "Repeated label",
        )
        .unwrap();
}

fn row(
    entity_id: String,
    id: String,
    predicate: &str,
    source_url: String,
    value: Value,
    observed_unix: i64,
) -> Observation {
    Observation {
        id,
        entity_id,
        source_id: SOURCE.into(),
        source_url,
        predicate: predicate.into(),
        value: value.to_string(),
        observed_unix,
        applicable_build: "unverified".into(),
        mod_version: "unverified".into(),
        completeness: "partial".into(),
        policy_revision: "v1".into(),
    }
}

fn team(project: &str, team_id: &str, time: i64) -> Observation {
    let evidence = format!("modrinth:project:{project}");
    row(
        evidence.clone(),
        format!("{evidence}:{time}:team"),
        "provider_claim.team",
        format!("https://api.modrinth.com/v2/project/{project}"),
        json!(team_id),
        time,
    )
}

fn membership(project: &str, team_id: &str, account: &str, time: i64) -> Observation {
    let entity = format!("modrinth:creator:{account}");
    row(
        entity.clone(),
        format!("{entity}:{project}:{time}:membership"),
        "provider_claim.team_membership",
        format!("https://api.modrinth.com/v2/team/{team_id}/members"),
        json!({"project_id":project,"team_id":team_id,"profile_url":format!("https://modrinth.com/user/{account}"),
            "username":"same_label","role":"Maintainer","scope":"recorded only"}),
        time,
    )
}

fn reverse(store: &Store, project: &str) -> Value {
    store
        .modrinth_project_creators(&format!("modrinth:project:{project}"))
        .unwrap()
}

fn unknown(view: Value) {
    assert_eq!(view["coverage"], "unknown");
    assert_eq!(view["members"], json!([]));
    assert!(
        view["coverage_note"]
            .as_str()
            .unwrap()
            .contains("not an absence")
    );
}

#[test]
fn exact_project_and_team_keep_duplicate_display_names_separate() {
    let mut store = store();
    store
        .import(&[
            team(ONE, TEAM, 10),
            team(TWO, TEAM, 10),
            membership(TWO, TEAM, "Account1", 10),
            membership(ONE, TEAM, "Account2", 10),
            membership(ONE, TEAM, "Account1", 10),
        ])
        .unwrap();
    let view = reverse(&store, ONE);
    assert_eq!(view["coverage"], "partial");
    let evidence = view["members"].as_array().unwrap();
    assert_eq!(evidence.len(), 2);
    assert_eq!(evidence[0]["account_id"], "modrinth:creator:Account1");
    assert_eq!(
        evidence[0]["profile_url"],
        "https://modrinth.com/user/Account1"
    );
    assert_eq!(evidence[0]["policy_revision"], "v1");
    assert_eq!(evidence[0]["completeness"], "partial");
    assert_eq!(evidence[1]["account_id"], "modrinth:creator:Account2");
    assert_eq!(evidence[0]["username"], evidence[1]["username"]);
    assert_eq!(reverse(&store, TWO)["members"].as_array().unwrap().len(), 1);
}

#[test]
fn unknown_wrong_case_or_withdrawn_are_not_none_and_no_name_fallback() {
    let mut store = store();
    store
        .import(&[team(ONE, TEAM, 10), membership(ONE, TEAM, "Account1", 10)])
        .unwrap();
    unknown(reverse(&store, TWO));
    unknown(reverse(&store, "project1"));
    assert!(store.modrinth_project_creators("Synthetic mod").is_err());
    assert!(
        store
            .modrinth_project_creators("modrinth:creator:Account1")
            .is_err()
    );
    store
        .set_source_policy(SOURCE, "https://example.org/policy", true, false, "v1")
        .unwrap();
    unknown(reverse(&store, ONE));
    store
        .set_source_policy(SOURCE, "https://example.org/policy", true, true, "v2")
        .unwrap();
    unknown(reverse(&store, ONE));
}

#[test]
fn false_source_team_account_and_duplicate_keys_cannot_create_an_edge() {
    for kind in ["provider", "endpoint", "account", "team", "duplicate"] {
        let mut store = store();
        let mut claim = membership(ONE, TEAM, "Account1", 10);
        let mut parsed: Value = serde_json::from_str(&claim.value).unwrap();
        match kind {
            "provider" => claim.source_id = "unrelated-fixture".into(),
            "endpoint" => {
                claim.source_url = "https://api.modrinth.com/v2/team/Another1/members".into()
            }
            "account" => parsed["profile_url"] = json!("https://modrinth.com/user/Account2"),
            "team" => parsed["team_id"] = json!("Another1"),
            _ => {}
        }
        claim.value = parsed.to_string();
        if kind == "duplicate" {
            claim.value.pop();
            claim.value.push_str(r#", "projec\u0074_id": "Project2"}"#);
        }
        store.import(&[team(ONE, TEAM, 10), claim]).unwrap();
        unknown(reverse(&store, ONE));
    }
}

#[test]
fn replaced_team_does_not_revive_older_memberships_and_ambiguous_new_team_is_unknown() {
    let mut store = store();
    store
        .import(&[
            team(ONE, TEAM, 10),
            membership(ONE, TEAM, "Account1", 10),
            team(ONE, "NextTeam", 11),
        ])
        .unwrap();
    unknown(reverse(&store, ONE));
    store
        .import(&[membership(ONE, "NextTeam", "Account2", 11)])
        .unwrap();
    assert_eq!(
        reverse(&store, ONE)["members"][0]["account_id"],
        "modrinth:creator:Account2"
    );
    let mut conflict = team(ONE, "AnyTeam1", 11);
    conflict.id = "ambiguous-second-team-at-same-time".into();
    store.import(&[conflict]).unwrap();
    unknown(reverse(&store, ONE));
}

#[test]
fn exact_project_filter_runs_before_bounded_membership_cap() {
    let mut store = store();
    let mut data = vec![
        team(ONE, TEAM, 10),
        team(TWO, TEAM, 10),
        membership(TWO, TEAM, "Account1", 10),
    ];
    for n in 0..101 {
        let id = format!("Z{n:07}");
        register(&store, &id);
        data.push(membership(ONE, TEAM, &id, 10));
    }
    store.import(&data).unwrap();
    unknown(reverse(&store, ONE));
    assert_eq!(reverse(&store, TWO)["members"].as_array().unwrap().len(), 1);
}
