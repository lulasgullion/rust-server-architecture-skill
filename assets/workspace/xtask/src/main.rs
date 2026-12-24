mod http_contract;
mod persistence;
use serde::Deserialize;
use std::{
    collections::{BTreeMap, BTreeSet},
    env, fs,
    path::{Path, PathBuf},
    process::{Command, ExitCode},
};
use syn::{
    visit::{self, Visit},
    Item, UseTree, Visibility,
};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Policy {
    version: u32,
    crates: Vec<CratePolicy>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct CratePolicy {
    name: String,
    path: String,
    role: String,
    allow: Vec<String>,
}

#[derive(Deserialize)]
struct Metadata {
    packages: Vec<Package>,
    workspace_members: Vec<String>,
}

#[derive(Deserialize)]
struct Package {
    id: String,
    name: String,
    manifest_path: PathBuf,
    dependencies: Vec<Dependency>,
}

#[derive(Deserialize)]
struct Dependency {
    name: String,
    rename: Option<String>,
    path: Option<PathBuf>,
}

fn cargo(root: &Path, args: &[&str]) -> Result<()> {
    println!("+ cargo {}", args.join(" "));
    let mut command = Command::new("cargo");
    command.args(args).current_dir(root);
    if args.first() == Some(&"test") {
        // Integration tests rebuild xtask.exe. Windows cannot replace our running executable.
        let target = env::var_os("CARGO_TARGET_DIR")
            .map(PathBuf::from)
            .unwrap_or_else(|| root.join("target"));
        let target = if target.is_absolute() {
            target
        } else {
            root.join(target)
        };
        command.env("CARGO_TARGET_DIR", target.join("verification"));
    }
    let status = command.status()?;
    if !status.success() {
        return Err(format!("cargo {} failed: {status}", args.join(" ")).into());
    }
    Ok(())
}

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{error}");
            ExitCode::FAILURE
        }
    }
}

fn run() -> Result<()> {
    let args: Vec<_> = env::args().skip(1).collect();
    let command = args.first().map(String::as_str).unwrap_or("verify");
    if !matches!(command, "architecture" | "verify")
        || args.len() > 2
        || (command == "verify" && args.len() > 1)
    {
        return Err("usage: cargo xtask [verify | architecture [workspace-path]]".into());
    }
    let default_root = Path::new(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .ok_or("missing workspace root")?;
    let root = args
        .get(1)
        .map(Path::new)
        .unwrap_or(default_root)
        .canonicalize()?;
    architecture(&root)?;
    if command == "verify" {
        cargo(&root, &["fmt", "--all", "--", "--check"])?;
        cargo(
            &root,
            &[
                "clippy",
                "--workspace",
                "--all-targets",
                "--all-features",
                "--locked",
                "--",
                "-D",
                "warnings",
            ],
        )?;
        cargo(
            &root,
            &["test", "--workspace", "--all-features", "--locked"],
        )?;
    }
    println!("PASS: {command}");
    Ok(())
}

fn diagnostic(errors: &mut Vec<String>, rule: &str, path: &str, message: &str) {
    errors.push(format!("{rule} {path}: {message}"));
}

fn allowed_internal(from: &str, to: &str) -> bool {
    match from {
        "app" => matches!(to, "runtime" | "web" | "validation" | "infra"),
        "web" => to == "validation",
        _ => false,
    }
}

fn check_dependencies(
    package: &Package,
    policy: &CratePolicy,
    rules: &BTreeMap<&str, &CratePolicy>,
    root: &Path,
    errors: &mut Vec<String>,
) {
    for dependency in &package.dependencies {
        if !policy.allow.contains(&dependency.name) {
            diagnostic(
                errors,
                "A002",
                &policy.path,
                &format!(
                    "undeclared dependency {} (use the real package name)",
                    dependency.name
                ),
            );
        }
        if let Some(target) = rules.get(dependency.name.as_str()) {
            if !allowed_internal(&policy.role, &target.role) {
                diagnostic(
                    errors,
                    "A001",
                    &policy.path,
                    &format!(
                        "forbidden role dependency {} -> {}",
                        policy.role, target.role
                    ),
                );
            }
            let expected = root.join(&target.path).canonicalize().ok();
            let actual = dependency.path.as_ref().and_then(|p| p.canonicalize().ok());
            if actual.is_none() || actual != expected {
                diagnostic(
                    errors,
                    "A002",
                    &policy.path,
                    &format!(
                        "{} must resolve to its registered workspace path",
                        dependency.name
                    ),
                );
            }
        } else if dependency.path.is_some() {
            diagnostic(
                errors,
                "A002",
                &policy.path,
                "local path dependencies must be registered workspace crates",
            );
        }
    }
}

fn architecture(root: &Path) -> Result<()> {
    let policy: Policy = toml::from_str(&fs::read_to_string(root.join("architecture.toml"))?)?;
    if policy.version != 1 {
        return Err("unsupported architecture policy version".into());
    }
    let mut errors = Vec::new();
    let manifest: toml::Value = toml::from_str(&fs::read_to_string(root.join("Cargo.toml"))?)?;
    if manifest
        .get("workspace")
        .and_then(|v| v.get("lints"))
        .and_then(|v| v.get("rust"))
        .and_then(|v| v.get("unsafe_code"))
        .and_then(toml::Value::as_str)
        != Some("forbid")
    {
        diagnostic(
            &mut errors,
            "A003",
            "Cargo.toml",
            "workspace.lints.rust.unsafe_code must be forbid",
        );
    }
    let output = Command::new("cargo")
        .args([
            "metadata",
            "--format-version",
            "1",
            "--no-deps",
            "--all-features",
            "--locked",
        ])
        .current_dir(root)
        .output()?;
    if !output.status.success() {
        return Err(format!(
            "cargo metadata failed: {}",
            String::from_utf8_lossy(&output.stderr)
        )
        .into());
    }
    let metadata: Metadata = serde_json::from_slice(&output.stdout)?;
    let mut rules = BTreeMap::new();
    let mut paths = BTreeSet::new();
    for entry in &policy.crates {
        if rules.insert(entry.name.as_str(), entry).is_some() || !paths.insert(&entry.path) {
            diagnostic(
                &mut errors,
                "A001",
                &entry.path,
                "duplicate crate name/path",
            );
        }
        if !matches!(
            entry.role.as_str(),
            "app" | "runtime" | "validation" | "web" | "infra" | "tooling"
        ) {
            diagnostic(&mut errors, "A001", &entry.path, "unknown crate role");
        }
        let path = Path::new(&entry.path);
        if path.is_absolute()
            || path
                .components()
                .any(|c| !matches!(c, std::path::Component::Normal(_)))
        {
            return Err(format!(
                "A001 {}: crate path must be relative without traversal",
                entry.path
            )
            .into());
        }
    }
    let mut seen = BTreeSet::new();
    for package in metadata
        .packages
        .iter()
        .filter(|p| metadata.workspace_members.contains(&p.id))
    {
        seen.insert(package.name.as_str());
        let Some(entry) = rules.get(package.name.as_str()) else {
            diagnostic(
                &mut errors,
                "A001",
                &package.name,
                "workspace crate is not registered",
            );
            continue;
        };
        let expected = root.join(&entry.path).join("Cargo.toml").canonicalize()?;
        if !expected.starts_with(root) || package.manifest_path.canonicalize()? != expected {
            diagnostic(
                &mut errors,
                "A001",
                &entry.path,
                "manifest path does not match workspace policy",
            );
        }
        check_dependencies(package, entry, &rules, root, &mut errors);
        let package_manifest: toml::Value =
            toml::from_str(&fs::read_to_string(&package.manifest_path)?)?;
        if package_manifest
            .get("lints")
            .and_then(|v| v.get("workspace"))
            .and_then(toml::Value::as_bool)
            != Some(true)
        {
            diagnostic(
                &mut errors,
                "A003",
                &entry.path,
                "crate must inherit workspace lints",
            );
        }
        if entry.role == "tooling" {
            continue;
        }
        let source_root = root.join(&entry.path).join("src");
        if !source_root.is_dir() {
            return Err(format!("A001 {}: missing src directory", entry.path).into());
        }
        if entry.role == "app" {
            check_module_layout(&source_root, &mut errors)?;
        }
        let mut files = Vec::new();
        collect_rs(&source_root, &mut files)?;
        let aliases: BTreeMap<String, String> = package
            .dependencies
            .iter()
            .map(|d| {
                (
                    d.rename.as_ref().unwrap_or(&d.name).replace('-', "_"),
                    d.name.replace('-', "_"),
                )
            })
            .collect();
        for path in files {
            let relative = path
                .strip_prefix(&source_root)?
                .to_string_lossy()
                .replace('\\', "/");
            let display = path
                .strip_prefix(root)?
                .to_string_lossy()
                .replace('\\', "/");
            let source = fs::read_to_string(&path)?;
            let tree = syn::parse_file(&source)
                .map_err(|e| format!("{display}: Rust parse error: {e}"))?;
            check_source(
                &relative,
                &display,
                &tree,
                &aliases,
                entry.role == "app",
                &mut errors,
            );
        }
    }
    for entry in &policy.crates {
        if !seen.contains(entry.name.as_str()) {
            diagnostic(
                &mut errors,
                "A001",
                &entry.path,
                "registered crate is not a workspace member",
            );
        }
    }
    errors.sort();
    errors.dedup();
    if !errors.is_empty() {
        return Err(format!(
            "Architecture check failed ({}):\n{}",
            errors.len(),
            errors.join("\n")
        )
        .into());
    }
    Ok(())
}

fn collect_rs(root: &Path, files: &mut Vec<PathBuf>) -> Result<()> {
    for entry in fs::read_dir(root)? {
        let entry = entry?;
        let kind = entry.file_type()?;
        if kind.is_symlink() {
            return Err(format!(
                "A008 {}: source symlinks are not allowed",
                entry.path().display()
            )
            .into());
        }
        if kind.is_dir() {
            collect_rs(&entry.path(), files)?;
        } else if entry.path().extension().is_some_and(|ext| ext == "rs") {
            files.push(entry.path());
        }
    }
    Ok(())
}

fn check_module_layout(src: &Path, errors: &mut Vec<String>) -> Result<()> {
    let modules = src.join("modules");
    if !modules.is_dir() || !modules.join("mod.rs").is_file() {
        diagnostic(
            errors,
            "A004",
            &src.display().to_string(),
            "app must have modules/mod.rs",
        );
        return Ok(());
    }
    for entry in fs::read_dir(modules)? {
        let entry = entry?;
        let path = entry.path();
        if path.is_dir() && !path.join("mod.rs").is_file()
            || path.is_file()
                && path.extension().is_some_and(|x| x == "rs")
                && path.file_name().is_some_and(|x| x != "mod.rs")
        {
            diagnostic(
                errors,
                "A004",
                &path.display().to_string(),
                "application modules must use modules/<name>/mod.rs",
            );
        }
    }
    Ok(())
}

fn flatten_use(tree: &UseTree, prefix: Vec<String>, paths: &mut Vec<Vec<String>>) {
    match tree {
        UseTree::Path(p) => {
            let mut prefix = prefix;
            prefix.push(p.ident.to_string());
            flatten_use(&p.tree, prefix, paths);
        }
        UseTree::Name(n) => {
            let mut prefix = prefix;
            prefix.push(n.ident.to_string());
            paths.push(prefix);
        }
        UseTree::Rename(n) => {
            let mut prefix = prefix;
            prefix.push(n.ident.to_string());
            paths.push(prefix);
        }
        UseTree::Glob(_) => {
            let mut prefix = prefix;
            prefix.push("*".into());
            paths.push(prefix);
        }
        UseTree::Group(group) => {
            for item in &group.items {
                flatten_use(item, prefix.clone(), paths);
            }
        }
    }
}

fn check_source(
    relative: &str,
    display: &str,
    tree: &syn::File,
    aliases: &BTreeMap<String, String>,
    app: bool,
    errors: &mut Vec<String>,
) {
    let parts: Vec<_> = relative.split('/').collect();
    if parts
        .iter()
        .any(|p| matches!(p.trim_end_matches(".rs"), "application" | "infrastructure"))
    {
        diagnostic(errors, "A008", display, "use service/infra layer names");
    }
    let in_module = app && parts.len() >= 3 && parts[0] == "modules";
    if app {
        for message in persistence::violations(relative, tree, aliases) {
            diagnostic(errors, "A010", display, message);
        }
    }
    let facade = in_module && parts.len() == 3 && parts[2] == "mod.rs";
    let layer = if in_module {
        parts[2].trim_end_matches(".rs")
    } else {
        ""
    };
    if in_module && relative.ends_with("/http/dto.rs") {
        for item in &tree.items {
            if let Item::Struct(dto) = item {
                if dto.ident.to_string().ends_with("Request") {
                    for field in &dto.fields {
                        if !field.attrs.iter().any(|a| a.path().is_ident("garde")) {
                            diagnostic(
                                errors,
                                "A009",
                                display,
                                "request DTO fields must declare garde validation beside the field",
                            );
                        }
                    }
                }
            }
        }
    }
    for (rule, message) in http_contract::violations(
        tree,
        app && parts.iter().any(|p| p.trim_end_matches(".rs") == "http"),
        in_module && layer == "types",
    ) {
        diagnostic(errors, rule, display, message);
    }
    if facade {
        for item in &tree.items {
            match item {
                Item::Mod(module) if matches!(module.vis, Visibility::Inherited) && module.content.is_none() => {}
                Item::Use(item) if !matches!(item.vis, Visibility::Inherited) => {
                    let mut paths = Vec::new();
                    flatten_use(&item.tree, Vec::new(), &mut paths);
                    for path in paths {
                        let first = path.iter().find(|p| p.as_str() != "self").map(String::as_str).unwrap_or("");
                        if !matches!(first, "types" | "error" | "config" | "service" | "queries" | "http") || path.iter().any(|p| p == "*") {
                            diagnostic(errors, "A005", display, "facade must explicitly re-export module API or HTTP composition entry, never store/infra/globs");
                        }
                    }
                }
                _ => diagnostic(errors, "A004", display, "module facade permits only private external mod declarations and explicit pub use"),
            }
        }
    }
    let mut checker = SourceChecker {
        display,
        aliases,
        errors,
        core_layer: matches!(
            layer,
            "service" | "queries" | "types" | "error" | "config" | "audit"
        ),
        pure: matches!(layer, "types" | "error" | "config" | "audit"),
    };
    checker.visit_file(tree);
}

struct SourceChecker<'a> {
    display: &'a str,
    aliases: &'a BTreeMap<String, String>,
    errors: &'a mut Vec<String>,
    core_layer: bool,
    pure: bool,
}

impl SourceChecker<'_> {
    fn path(&mut self, parts: &[String]) {
        const ADAPTERS: &[&str] = &[
            "axum",
            "axum_extra",
            "http",
            "hyper",
            "tower",
            "tower_http",
            "reqwest",
            "sea_orm",
            "sea_query",
            "sqlx",
            "diesel",
            "mysql",
            "mysql_async",
            "redis",
            "deadpool_redis",
            "server_web",
            "server_infra",
        ];
        for part in parts {
            let resolved = self.aliases.get(part).map(String::as_str).unwrap_or(part);
            if self.core_layer && (ADAPTERS.contains(&resolved) || part == "bootstrap") {
                diagnostic(self.errors, "A006", self.display, &format!("core layer references adapter {resolved}; move protocol/persistence logic to http/store/infra"));
            }
            if self.pure
                && matches!(
                    part.as_str(),
                    "store" | "infra" | "service" | "queries" | "http" | "bootstrap"
                )
            {
                diagnostic(
                    self.errors,
                    "A007",
                    self.display,
                    "types/error must not depend on implementation layers",
                );
            }
        }
    }
}

impl<'ast> Visit<'ast> for SourceChecker<'_> {
    fn visit_path(&mut self, path: &'ast syn::Path) {
        self.path(
            &path
                .segments
                .iter()
                .map(|s| s.ident.to_string())
                .collect::<Vec<_>>(),
        );
        visit::visit_path(self, path);
    }
    fn visit_item_use(&mut self, item: &'ast syn::ItemUse) {
        let mut paths = Vec::new();
        flatten_use(&item.tree, Vec::new(), &mut paths);
        for path in paths {
            self.path(&path);
        }
        visit::visit_item_use(self, item);
    }
    fn visit_attribute(&mut self, attribute: &'ast syn::Attribute) {
        if has_path_attribute(&attribute.meta) {
            diagnostic(
                self.errors,
                "A008",
                self.display,
                "path attributes bypass the source layout",
            );
        }
        visit::visit_attribute(self, attribute);
    }
    fn visit_macro(&mut self, mac: &'ast syn::Macro) {
        if mac
            .path
            .segments
            .last()
            .is_some_and(|s| s.ident == "include")
        {
            diagnostic(
                self.errors,
                "A008",
                self.display,
                "include! bypasses the source layout",
            );
        }
        visit::visit_macro(self, mac);
    }
}

fn has_path_attribute(meta: &syn::Meta) -> bool {
    if meta.path().is_ident("path") {
        return true;
    }
    if let syn::Meta::List(list) = meta {
        if list.path.is_ident("cfg_attr") {
            let parser = syn::punctuated::Punctuated::<syn::Meta, syn::Token![,]>::parse_terminated;
            if let Ok(items) = list.parse_args_with(parser) {
                return items.iter().any(has_path_attribute);
            }
        }
    }
    false
}

#[cfg(test)]
mod tests {
    use super::*;

    fn check(path: &str, code: &str, aliases: &[(&str, &str)]) -> Vec<String> {
        let tree = syn::parse_file(code).unwrap();
        let aliases = aliases
            .iter()
            .map(|(a, b)| (a.to_string(), b.to_string()))
            .collect();
        let mut errors = Vec::new();
        check_source(path, path, &tree, &aliases, true, &mut errors);
        errors
    }

    #[test]
    fn accepts_private_facade_and_explicit_exports() {
        assert!(check(
            "modules/sample/mod.rs",
            "mod service; mod store; pub use service::SampleService;",
            &[]
        )
        .is_empty());
    }
    #[test]
    fn rejects_public_implementation_modules() {
        for visibility in ["pub", "pub(crate)", "pub(super)"] {
            assert!(check(
                "modules/sample/mod.rs",
                &format!("{visibility} mod store;"),
                &[]
            )
            .iter()
            .any(|e| e.starts_with("A004")));
        }
    }
    #[test]
    fn rejects_nested_reexport_and_glob() {
        for source in [
            "pub use self::{store::SampleRow as Item};",
            "pub use service::*;",
        ] {
            assert!(check("modules/sample/mod.rs", source, &[])
                .iter()
                .any(|e| e.starts_with("A005")));
        }
    }
    #[test]
    fn request_dto_fields_must_declare_validation() {
        assert!(check(
            "modules/sample/http/dto.rs",
            "struct CreateRequest { name: String }",
            &[]
        )
        .iter()
        .any(|e| e.starts_with("A009")));
        assert!(check(
            "modules/sample/http/dto.rs",
            "struct CreateRequest { #[garde(length(min = 1))] name: String }",
            &[]
        )
        .is_empty());
        assert!(check(
            "modules/sample/http/dto.rs",
            "struct SampleResponse { name: String }",
            &[]
        )
        .is_empty());
    }
    #[test]
    fn rejects_http_and_orm_in_core_layers() {
        for path in [
            "modules/sample/service.rs",
            "modules/sample/queries/mod.rs",
            "modules/sample/types.rs",
            "modules/sample/error.rs",
        ] {
            assert!(check(path, "use axum::{http::StatusCode};", &[])
                .iter()
                .any(|e| e.starts_with("A006")));
        }
        assert!(check(
            "modules/sample/service.rs",
            "use database::{EntityTrait as E};",
            &[("database", "sea_orm")]
        )
        .iter()
        .any(|e| e.starts_with("A006")));
    }
    #[test]
    fn permits_adapters_in_http_and_store() {
        assert!(check("modules/sample/http.rs", "use axum::Router;", &[]).is_empty());
        assert!(check("modules/sample/store.rs", "use sea_orm::EntityTrait;", &[]).is_empty());
    }
    #[test]
    fn ignores_comments_and_strings() {
        assert!(check(
            "modules/sample/service.rs",
            "// use axum::Router;\nfn explain() { let _ = \"sqlx::query\"; }",
            &[]
        )
        .is_empty());
    }
    #[test]
    fn rejects_implementation_import_in_domain_types() {
        assert!(
            check("modules/sample/types.rs", "use super::store::Row;", &[])
                .iter()
                .any(|e| e.starts_with("A007"))
        );
    }
    #[test]
    fn rejects_source_layout_bypasses() {
        for source in [
            "#[path = \"../elsewhere.rs\"] mod other;",
            "#[cfg_attr(unix, path = \"../elsewhere.rs\")] mod other;",
            "#[cfg_attr(unix, cfg_attr(feature = \"other\", path = \"../elsewhere.rs\"))] mod other;",
            "include!(\"generated.rs\");",
            "std::include!(\"generated.rs\");",
        ] {
            assert!(check("modules/sample/service.rs", source, &[])
                .iter()
                .any(|e| e.starts_with("A008")));
        }
    }
    #[test]
    fn enforces_dependency_direction_even_if_allowlisted() {
        assert!(!allowed_internal("validation", "app"));
        assert!(!allowed_internal("infra", "web"));
        assert!(!allowed_internal("app", "tooling"));
        assert!(allowed_internal("app", "infra"));
        assert!(allowed_internal("web", "validation"));
    }
    #[test]
    fn uses_real_dependency_name_not_alias() {
        let policy = CratePolicy {
            name: "p".into(),
            path: "p".into(),
            role: "validation".into(),
            allow: vec!["database".into()],
        };
        let package = Package {
            id: "p".into(),
            name: "p".into(),
            manifest_path: "p/Cargo.toml".into(),
            dependencies: vec![Dependency {
                name: "sqlx".into(),
                rename: Some("database".into()),
                path: None,
            }],
        };
        let mut errors = Vec::new();
        check_dependencies(
            &package,
            &policy,
            &BTreeMap::new(),
            Path::new("."),
            &mut errors,
        );
        assert!(errors
            .iter()
            .any(|e| e.starts_with("A002") && e.contains("sqlx")));
    }
}

#[cfg(test)]
mod configuration_contract_tests {
    use super::*;
    #[test]
    fn exported_configuration_remains_adapter_free() {
        let mut errors = Vec::new();
        let facade = syn::parse_file("mod config; pub use config::ModuleConfig;").unwrap();
        check_source(
            "modules/example/mod.rs",
            "fixture",
            &facade,
            &BTreeMap::new(),
            true,
            &mut errors,
        );
        assert!(errors.is_empty());
        let config =
            syn::parse_file("use axum::Router; pub struct ModuleConfig { router: Router }")
                .unwrap();
        check_source(
            "modules/example/config.rs",
            "fixture",
            &config,
            &BTreeMap::new(),
            true,
            &mut errors,
        );
        assert!(errors.iter().any(|e| e.starts_with("A006")));
    }
}
