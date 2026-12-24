//! File boundaries for table mappings and repository implementations (A010).
use std::collections::BTreeMap;
use syn::{
    punctuated::Punctuated,
    visit::{self, Visit},
    FnArg, ImplItem, Item, Meta, Path, Token, Type, UseTree,
};

pub(super) fn violations(
    relative: &str,
    tree: &syn::File,
    dependencies: &BTreeMap<String, String>,
) -> Vec<&'static str> {
    let parts: Vec<_> = relative.split('/').collect();
    let entity_file = parts.len() >= 5
        && parts[0] == "modules"
        && matches!(parts[2], "store" | "infra")
        && parts[parts.len() - 2] == "entity"
        && parts.last() != Some(&"mod.rs");
    let in_entity_directory = parts.contains(&"entity");
    let mut sqlx_roots = BTreeMap::from([("sqlx".to_owned(), "sqlx".to_owned())]);
    for (alias, package) in dependencies {
        if package == "sqlx" {
            sqlx_roots.insert(alias.clone(), package.clone());
        }
    }
    let mut checker = PersistenceChecker {
        entity_file,
        in_entity_directory,
        sqlx_names: sqlx_names(&tree.items, &sqlx_roots),
        sqlx_roots,
        inline_depth: 0,
        errors: Vec::new(),
    };
    checker.visit_file(tree);
    checker.errors
}

fn last_name(path: &Path) -> String {
    path.segments
        .last()
        .map(|s| s.ident.to_string())
        .unwrap_or_default()
}

// Resolve direct imports in this module, including grouped imports and `as`.
// Start nested modules with their own imports, as Rust does.
fn sqlx_names(items: &[Item], roots: &BTreeMap<String, String>) -> BTreeMap<String, String> {
    fn collect(
        tree: &UseTree,
        parent: Option<&syn::Ident>,
        roots: &BTreeMap<String, String>,
        names: &mut BTreeMap<String, String>,
    ) {
        match tree {
            UseTree::Group(group) => {
                for child in &group.items {
                    collect(child, parent, roots, names);
                }
            }
            UseTree::Path(path)
                if parent.is_some() || roots.contains_key(&path.ident.to_string()) =>
            {
                collect(&path.tree, Some(&path.ident), roots, names);
            }
            UseTree::Name(name) if parent.is_some() => {
                let binding = if name.ident == "self" {
                    parent.unwrap_or(&name.ident)
                } else {
                    &name.ident
                };
                names.insert(binding.to_string(), binding.to_string());
            }
            UseTree::Rename(rename)
                if parent.is_some() || roots.contains_key(&rename.ident.to_string()) =>
            {
                let source = if rename.ident == "self" {
                    parent.unwrap_or(&rename.ident)
                } else {
                    &rename.ident
                };
                names.insert(rename.rename.to_string(), source.to_string());
            }
            _ => {}
        }
    }
    let mut names = roots.clone();
    for item in items {
        if let Item::Use(import) = item {
            collect(&import.tree, None, roots, &mut names);
        }
    }
    names
}

fn mapping_attribute(meta: &Meta, sqlx_entity: bool, checker: &PersistenceChecker) -> bool {
    let Meta::List(list) = meta else { return false };
    if list.path.is_ident("derive") {
        return list
            .parse_args_with(Punctuated::<Path, Token![,]>::parse_terminated)
            .is_ok_and(|paths| {
                paths.iter().any(|path| {
                    matches!(
                        last_name(path).as_str(),
                        "DeriveEntityModel" | "DeriveEntity" | "DeriveModel"
                    ) || (sqlx_entity && checker.sqlx_name(path).as_deref() == Some("FromRow"))
                })
            });
    }
    if list.path.is_ident("cfg_attr") {
        return list
            .parse_args_with(Punctuated::<Meta, Token![,]>::parse_terminated)
            .is_ok_and(|items| {
                items
                    .iter()
                    .skip(1)
                    .any(|meta| mapping_attribute(meta, sqlx_entity, checker))
            });
    }
    false
}

struct PersistenceChecker {
    entity_file: bool,
    in_entity_directory: bool,
    sqlx_roots: BTreeMap<String, String>,
    sqlx_names: BTreeMap<String, String>,
    inline_depth: usize,
    errors: Vec<&'static str>,
}

impl PersistenceChecker {
    fn sqlx_name(&self, path: &Path) -> Option<String> {
        let first = path.segments.first()?.ident.to_string();
        let imported = self.sqlx_names.get(&first)?;
        if path.segments.len() == 1 {
            Some(imported.clone())
        } else {
            Some(last_name(path))
        }
    }

    fn sqlx_decoder(&self, item: &ImplItem) -> bool {
        let ImplItem::Fn(method) = item else {
            return false;
        };
        if method.sig.ident != "from_row" || method.sig.inputs.len() != 1 {
            return false;
        }
        let Some(FnArg::Typed(arg)) = method.sig.inputs.first() else {
            return false;
        };
        let Type::Reference(row) = &*arg.ty else {
            return false;
        };
        let Type::Path(row) = &*row.elem else {
            return false;
        };
        matches!(
            self.sqlx_name(&row.path).as_deref(),
            Some("AnyRow" | "PgRow" | "MySqlRow" | "SqliteRow")
        )
    }

    fn mapping(&mut self) {
        if !self.entity_file || self.inline_depth > 0 {
            self.errors.push("table mappings must be top-level items in modules/<name>/{store,infra}/.../entity/<table>.rs, separate from repositories");
        }
    }
    fn repository(&mut self, name: &str) {
        if self.in_entity_directory && name.ends_with("Repository") {
            self.errors.push("repository declarations and implementations must be outside entity files/directories");
        }
    }
}

impl<'ast> Visit<'ast> for PersistenceChecker {
    fn visit_item_mod(&mut self, item: &'ast syn::ItemMod) {
        if let Some((_, items)) = &item.content {
            let names = sqlx_names(items, &self.sqlx_roots);
            let outer_names = std::mem::replace(&mut self.sqlx_names, names);
            self.inline_depth += 1;
            visit::visit_item_mod(self, item);
            self.inline_depth -= 1;
            self.sqlx_names = outer_names;
        }
    }
    fn visit_item_struct(&mut self, item: &'ast syn::ItemStruct) {
        let name = item.ident.to_string();
        if item
            .attrs
            .iter()
            .any(|attr| mapping_attribute(&attr.meta, name.ends_with("Entity"), self))
        {
            self.mapping();
        }
        self.repository(&name);
        visit::visit_item_struct(self, item);
    }
    fn visit_item_trait(&mut self, item: &'ast syn::ItemTrait) {
        self.repository(&item.ident.to_string());
        visit::visit_item_trait(self, item);
    }
    fn visit_item_impl(&mut self, item: &'ast syn::ItemImpl) {
        if let Some((_, path, _)) = &item.trait_ {
            let name = last_name(path);
            if matches!(name.as_str(), "EntityTrait" | "ModelTrait") {
                self.mapping();
            }
            self.repository(&name);
        }
        if let Type::Path(ty) = &*item.self_ty {
            let name = last_name(&ty.path);
            if name.ends_with("Entity") {
                let sqlx_mapping = match &item.trait_ {
                    Some((_, path, _)) => self.sqlx_name(path).as_deref() == Some("FromRow"),
                    None => item.items.iter().any(|member| self.sqlx_decoder(member)),
                };
                if sqlx_mapping {
                    self.mapping();
                }
            }
            self.repository(&name);
        }
        visit::visit_item_impl(self, item);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn check(path: &str, source: &str) -> Vec<&'static str> {
        violations(path, &syn::parse_file(source).unwrap(), &BTreeMap::new())
    }

    #[test]
    fn rejects_combined_or_misplaced_orm_mappings() {
        for source in [
            "#[derive(DeriveEntityModel)] struct Model {} struct SampleRepository {}",
            "mod sample { #[derive(sea_orm::DeriveEntityModel)] struct Model {} }",
            "#[cfg_attr(feature = \"sql\", derive(DeriveEntityModel))] struct Model {}",
            "#[cfg_attr(unix, cfg_attr(feature = \"sql\", derive(DeriveModel)))] struct Model {}",
            "impl sea_orm::EntityTrait for Entity {}",
        ] {
            assert!(
                !check("modules/samples/store/mysql.rs", source).is_empty(),
                "{source}"
            );
        }
        let source = "#[derive(DeriveEntityModel)] struct Model {}";
        for path in [
            "modules/samples/types.rs",
            "entity/sample.rs",
            "modules/samples/store/mysql/entity/mod.rs",
        ] {
            assert!(!check(path, source).is_empty(), "{path}");
        }
    }

    #[test]
    fn rejects_repositories_or_inline_models_in_entity_files() {
        for source in [
            "struct SampleRepository {}",
            "trait SampleRepository {}",
            "impl SampleRepository {}",
            "impl SampleRepository for MySqlSamples {}",
            "mod nested { #[derive(DeriveEntityModel)] struct Model {} }",
        ] {
            assert!(
                !check("modules/samples/store/mysql/entity/sample.rs", source).is_empty(),
                "{source}"
            );
        }
    }

    #[test]
    fn recognizes_sqlx_table_decoders_in_their_module_scope() {
        let repository = "modules/samples/store/repository.rs";
        let entity = "modules/samples/store/entity/sample.rs";
        for source in [
            "#[derive(sqlx::FromRow)] struct SampleEntity { id: i64 }",
            "use sqlx::FromRow as Decode; #[cfg_attr(test, derive(Decode))] struct SampleEntity;",
            "use sqlx::FromRow; impl<'r> FromRow<'r, sqlx::postgres::PgRow> for SampleEntity {}",
            "use sqlx::mysql::MySqlRow as R; impl SampleEntity { fn from_row(r: &R) -> Self { todo!() } }",
            "impl SampleEntity { fn from_row(r: &sqlx::sqlite::SqliteRow) -> Self { todo!() } }",
            "use sqlx::postgres::{self, PgRow}; impl SampleEntity { fn from_row(r: &postgres::PgRow) -> Self { todo!() } }",
        ] {
            assert!(!check(repository, source).is_empty(), "{source}");
            assert!(check(entity, source).is_empty(), "{source}");
            assert!(!check(entity, &format!("mod nested {{ {source} }}")).is_empty());
        }
        let source = "use driver::FromRow; #[derive(FromRow)] struct SampleEntity;";
        let aliases = BTreeMap::from([("driver".into(), "sqlx".into())]);
        assert!(!violations(repository, &syn::parse_file(source).unwrap(), &aliases).is_empty());
    }

    #[test]
    fn leaves_query_projections_scalar_reads_and_unrelated_types_in_place() {
        let repository = "modules/samples/store/repository.rs";
        for source in [
            "#[derive(sqlx::FromRow)] struct SampleSummary { total: i64 }",
            "use sqlx::any::AnyRow; impl SampleSummary { fn from_row(r: &AnyRow) -> Self { todo!() } }",
            "use sqlx::{any::AnyRow, Row}; fn count(row: &AnyRow) -> i64 { row.get(0) }",
            "impl SampleRepository { fn find(r: &sqlx::any::AnyRow) { SampleEntity::from_row(r); } }",
            "use other::{FromRow, AnyRow}; #[derive(FromRow)] struct SampleEntity; impl SampleEntity { fn from_row(r: &AnyRow) -> Self { todo!() } }",
            "use sqlx::FromRow; mod inner { use other::FromRow; #[derive(FromRow)] struct SampleEntity; }",
        ] {
            assert!(check(repository, source).is_empty(), "{source}");
        }
    }

    #[test]
    fn accepts_separate_mapping_and_repository_files() {
        assert!(check("modules/samples/store/mysql/entity/sample.rs",
            "#[derive(DeriveEntityModel)] struct Model {} impl ActiveModelBehavior for ActiveModel {}"
        ).is_empty());
        assert!(check(
            "modules/samples/store/mysql/sample_repository.rs",
            "use super::entity::sample; struct SampleRepository {} impl SampleRepository {}"
        )
        .is_empty());
        assert!(check(
            "modules/samples/store/mysql/entity/mod.rs",
            "pub(super) mod sample;"
        )
        .is_empty());
        assert!(check(
            "modules/samples/types.rs",
            "struct Sample {} impl Sample {}"
        )
        .is_empty());
        assert!(check(
            "modules/samples/store/mysql/sample_repository.rs",
            "// #[derive(DeriveEntityModel)]\nfn note() { let _ = \"struct Model\"; }"
        )
        .is_empty());
    }
}
