//! Exercise the actual CLI and Cargo metadata against isolated workspace mutations.
use std::{
    fs,
    path::{Path, PathBuf},
    process::Command,
    sync::atomic::{AtomicU64, Ordering},
};

static NEXT: AtomicU64 = AtomicU64::new(0);

struct Fixture(PathBuf);

impl Fixture {
    fn new() -> Self {
        let nonce = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let root = std::env::temp_dir().join(format!(
            "rust-architecture-{}-{nonce}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&root).unwrap();
        let source = Path::new(env!("CARGO_MANIFEST_DIR")).parent().unwrap();
        for name in [
            "Cargo.toml",
            "Cargo.lock",
            "architecture.toml",
            "crates",
            "apps",
            "xtask",
        ] {
            copy_tree(&source.join(name), &root.join(name));
        }
        if source.join("migrations").is_dir() {
            copy_tree(&source.join("migrations"), &root.join("migrations"));
        }
        Self(root)
    }

    fn write(&self, path: &str, content: &str) {
        let path = self.0.join(path);
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        fs::write(path, content).unwrap();
    }

    fn append(&self, path: &str, content: &str) {
        use std::io::Write;
        let mut file = fs::OpenOptions::new()
            .append(true)
            .open(self.0.join(path))
            .unwrap();
        writeln!(file, "\n{content}").unwrap();
    }

    fn replace(&self, path: &str, before: &str, after: &str) {
        let content = fs::read_to_string(self.0.join(path))
            .unwrap()
            .replace("\r\n", "\n");
        assert!(
            content.contains(before),
            "fixture replacement must affect {path}"
        );
        self.write(path, &content.replace(before, after));
    }

    fn check(&self, expected: Option<&str>) {
        let output = Command::new(env!("CARGO_BIN_EXE_xtask"))
            .arg("architecture")
            .arg(&self.0)
            .output()
            .unwrap();
        let diagnostic = format!(
            "{}{}",
            String::from_utf8_lossy(&output.stdout),
            String::from_utf8_lossy(&output.stderr)
        );
        match expected {
            Some(rule) => {
                assert!(!output.status.success(), "must reject {rule}: {diagnostic}");
                assert!(diagnostic.contains(rule), "expected {rule}: {diagnostic}");
            }
            None => assert!(output.status.success(), "{diagnostic}"),
        }
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        // The constructor creates this unique directory under the OS temporary root.
        if self.0.parent() == Some(std::env::temp_dir().as_path()) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }
}

fn copy_tree(source: &Path, target: &Path) {
    if source.is_file() {
        fs::copy(source, target).unwrap();
        return;
    }
    fs::create_dir(target).unwrap();
    for entry in fs::read_dir(source).unwrap() {
        let entry = entry.unwrap();
        copy_tree(&entry.path(), &target.join(entry.file_name()));
    }
}

#[test]
fn accepts_unchanged_workspace() {
    Fixture::new().check(None);
}

#[test]
fn rejects_public_implementation() {
    let fixture = Fixture::new();
    fixture.write(
        "apps/demo-server/src/modules/fixture_owner/mod.rs",
        "pub(crate) mod service;",
    );
    fixture.check(Some("A004"));
}

#[test]
fn rejects_renamed_http_dependency_in_service() {
    let fixture = Fixture::new();
    fixture.write(
        "apps/demo-server/src/modules/fixture_owner/mod.rs",
        "mod service;",
    );
    fixture.replace(
        "apps/demo-server/Cargo.toml",
        "axum.workspace = true",
        "transport = { package = \"axum\", version = \"0.8\" }",
    );
    fixture.write(
        "apps/demo-server/src/modules/fixture_owner/service.rs",
        "use transport::{http::StatusCode};\n",
    );
    fixture.check(Some("A006"));
}

#[test]
fn rejects_target_specific_dependency_outside_allowlist() {
    let fixture = Fixture::new();
    let path = "crates/server-validation/Cargo.toml";
    let mut content = fs::read_to_string(fixture.0.join(path)).unwrap();
    content.push_str("\n[target.'cfg(unix)'.dev-dependencies]\nwire = { package = \"axum\", version = \"0.8\" }\n");
    fixture.write(path, &content);
    fixture.check(Some("A002"));
}

#[test]
fn rejects_wrong_framework_direction_even_when_allowlisted() {
    let fixture = Fixture::new();
    fixture.append(
        "crates/server-infra/Cargo.toml",
        "[dependencies.server-web]\npath = \"../server-web\"",
    );
    let mut contract: toml::Table = fs::read_to_string(fixture.0.join("architecture.toml"))
        .unwrap()
        .parse()
        .unwrap();
    let infra = contract["crates"]
        .as_array_mut()
        .unwrap()
        .iter_mut()
        .find(|entry| entry["role"].as_str() == Some("infra"))
        .unwrap();
    infra["allow"]
        .as_array_mut()
        .unwrap()
        .push("server-web".into());
    fixture.write("architecture.toml", &toml::to_string(&contract).unwrap());
    fixture.check(Some("A001"));
}

#[test]
fn rejects_unregistered_workspace_member() {
    let fixture = Fixture::new();
    fixture.write(
        "crates/unregistered/Cargo.toml",
        "[package]\nname = \"unregistered\"\nversion = \"0.1.0\"\nedition = \"2021\"\n",
    );
    fixture.write("crates/unregistered/src/lib.rs", "pub struct Additional;\n");
    fixture.check(Some("A001"));
}

#[test]
fn rejects_removed_lint_inheritance() {
    let fixture = Fixture::new();
    fixture.replace(
        "crates/server-infra/Cargo.toml",
        "[lints]\nworkspace = true",
        "",
    );
    fixture.check(Some("A003"));
}

#[test]
fn rejects_flat_application_module() {
    let fixture = Fixture::new();
    fixture.write(
        "apps/demo-server/src/modules/fixture_flat.rs",
        "pub struct Sample;\n",
    );
    fixture.check(Some("A004"));
}

#[test]
fn compiler_rejects_cross_module_private_store_access() {
    let fixture = Fixture::new();
    fixture.write(
        "apps/demo-server/src/modules/fixture_owner/mod.rs",
        "mod store;",
    );
    fixture.write(
        "apps/demo-server/src/modules/fixture_owner/store.rs",
        "pub struct Row;\n",
    );
    fixture.append(
        "apps/demo-server/src/modules/mod.rs",
        "mod fixture_owner;\nmod fixture_consumer;",
    );
    fixture.write(
        "apps/demo-server/src/modules/fixture_consumer/mod.rs",
        "mod service;\n",
    );
    fixture.write(
        "apps/demo-server/src/modules/fixture_consumer/service.rs",
        "fn leak() -> crate::modules::fixture_owner::store::Row { todo!() }\n",
    );
    fixture.check(None); // Source layout is legal; privacy is the compiler's responsibility.
    let probe_target = std::env::var_os("CARGO_TARGET_DIR")
        .map(PathBuf::from)
        .unwrap_or_else(|| fixture.0.join("target"))
        .join("privacy-probe");
    let output = Command::new("cargo")
        .args(["check", "-p", "demo-server", "--locked", "--offline"])
        .env("CARGO_TARGET_DIR", probe_target)
        .current_dir(&fixture.0)
        .output()
        .unwrap();
    let error = String::from_utf8_lossy(&output.stderr);
    assert!(
        !output.status.success() && error.contains("E0603"),
        "{error}"
    );
}

#[test]
fn rejects_entity_repository_combination() {
    let fixture = Fixture::new();
    fixture.write(
        "apps/demo-server/src/modules/fixture_owner/mod.rs",
        "mod store;",
    );
    fixture.write(
        "apps/demo-server/src/modules/fixture_owner/store/mysql/sample_repository.rs",
        "mod sample { #[derive(DeriveEntityModel)] struct Model {} }\nstruct SampleRepository {}\n",
    );
    fixture.check(Some("A010"));
}

#[test]
fn sqlx_table_mapper_belongs_in_entity_file_and_projections_can_stay_in_repository() {
    let fixture = Fixture::new();
    fixture.write(
        "apps/demo-server/src/modules/fixture_owner/mod.rs",
        "mod store;",
    );
    let entity = "apps/demo-server/src/modules/fixture_owner/store/entity/sample.rs";
    let repository = "apps/demo-server/src/modules/fixture_owner/store/sample_repository.rs";
    let table_mapper = r#"
        use sqlx::{any::AnyRow, Row};
        struct SampleEntity { id: i64 }
        impl SampleEntity {
            fn from_row(row: &AnyRow) -> sqlx::Result<Self> {
                Ok(Self { id: row.try_get("id")? })
            }
        }
    "#;
    let projection = r#"
        #[derive(sqlx::FromRow)]
        struct SampleSummary { total: i64 }
        struct SampleRepository;
    "#;
    fixture.write(entity, table_mapper);
    fixture.write(repository, projection);
    fixture.check(None);

    fixture.write(entity, "");
    fixture.write(
        repository,
        &format!("{projection}\nmod records {{ {table_mapper} }}"),
    );
    fixture.check(Some("A010"));
}

#[test]
fn controller_cannot_replace_validated_input_with_raw_json() {
    let fixture = Fixture::new();
    let path = "apps/demo-server/src/modules/fixture_owner/http/mod.rs";
    fixture.write(
        "apps/demo-server/src/modules/fixture_owner/mod.rs",
        "mod http;",
    );
    fixture.write(
        path,
        "async fn receive(ValidatedJson(input): ValidatedJson<InputRequest>) {}",
    );
    fixture.check(None);
    fixture.replace(
        path,
        "ValidatedJson(input): ValidatedJson<InputRequest>",
        "Json(input): Json<InputRequest>",
    );
    fixture.check(Some("A009"));
}
