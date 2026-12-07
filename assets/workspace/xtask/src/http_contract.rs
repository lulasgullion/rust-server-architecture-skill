//! Syntax/convention checks. Rust visibility and compile-time DTO bounds supply the other gates.
use std::collections::BTreeMap;
use syn::{
    visit::{self, Visit},
    Item, Type, UseTree,
};
pub fn violations(tree: &syn::File, http: bool, domain: bool) -> Vec<(&'static str, &'static str)> {
    let mut checker = Checker {
        aliases: BTreeMap::new(),
        types: BTreeMap::new(),
        errors: Vec::new(),
        http,
        domain,
    };
    for item in &tree.items {
        match item {
            Item::Use(u) => collect(&u.tree, &mut checker.aliases),
            Item::Type(t) => {
                checker.types.insert(t.ident.to_string(), (*t.ty).clone());
            }
            _ => {}
        }
    }
    checker.visit_file(tree);
    checker.errors
}
fn collect(tree: &UseTree, map: &mut BTreeMap<String, String>) {
    match tree {
        UseTree::Path(p) => collect(&p.tree, map),
        UseTree::Group(g) => {
            for i in &g.items {
                collect(i, map)
            }
        }
        UseTree::Rename(r) => {
            map.insert(r.rename.to_string(), r.ident.to_string());
        }
        _ => {}
    }
}
struct Checker {
    aliases: BTreeMap<String, String>,
    types: BTreeMap<String, Type>,
    errors: Vec<(&'static str, &'static str)>,
    http: bool,
    domain: bool,
}
impl Checker {
    fn name(&self, path: &syn::Path) -> String {
        let name = path
            .segments
            .last()
            .map(|s| s.ident.to_string())
            .unwrap_or_default();
        self.aliases.get(&name).cloned().unwrap_or(name)
    }
    fn raw(&self, ty: &Type, depth: usize) -> bool {
        if depth > 16 {
            return true;
        }
        match ty {
            Type::Path(p) => {
                let name = self.name(&p.path);
                if matches!(
                    name.as_str(),
                    "Json"
                        | "Query"
                        | "Form"
                        | "Request"
                        | "RawQuery"
                        | "Bytes"
                        | "String"
                        | "Multipart"
                        | "Body"
                ) {
                    return true;
                }
                if self
                    .types
                    .get(&name)
                    .is_some_and(|t| self.raw(t, depth + 1))
                {
                    return true;
                }
                p.path.segments.iter().any(|s| {
                    if let syn::PathArguments::AngleBracketed(a) = &s.arguments {
                        a.args.iter().any(
                            |a| matches!(a,syn::GenericArgument::Type(t) if self.raw(t,depth+1)),
                        )
                    } else {
                        false
                    }
                })
            }
            Type::Reference(r) => self.raw(&r.elem, depth + 1),
            Type::Tuple(t) => t.elems.iter().any(|t| self.raw(t, depth + 1)),
            _ => false,
        }
    }
}
impl<'a> Visit<'a> for Checker {
    fn visit_item_mod(&mut self, item: &'a syn::ItemMod) {
        if item.attrs.iter().any(|a| {
            a.path().is_ident("cfg")
                && a.parse_args::<syn::Path>()
                    .is_ok_and(|p| p.is_ident("test"))
        }) {
            return;
        }
        visit::visit_item_mod(self, item);
    }
    fn visit_item_fn(&mut self, item: &'a syn::ItemFn) {
        let middleware = item.sig.inputs.iter().any(|a| matches!(a, syn::FnArg::Typed(a) if matches!(&*a.ty, Type::Path(p) if self.name(&p.path) == "Next")));
        if self.http
            && item.sig.asyncness.is_some()
            && item
                .sig
                .inputs
                .iter()
                .any(|a| matches!(a,syn::FnArg::Typed(a) if self.raw(&a.ty,0) && !(middleware && matches!(&*a.ty, Type::Path(p) if self.name(&p.path) == "Request"))))
        {
            self.errors.push(("A009","HTTP async function inputs must use ValidatedJson/Query/Form, not raw body extractors or aliases"));
        }
        visit::visit_item_fn(self, item);
    }
    fn visit_item_struct(&mut self, item: &'a syn::ItemStruct) {
        if self.http
            && item.ident.to_string().ends_with("Request")
            && item
                .fields
                .iter()
                .any(|f| !f.attrs.iter().any(|a| a.path().is_ident("garde")))
        {
            self.errors
                .push(("A009", "every Request DTO field must declare garde rules"));
        }
        visit::visit_item_struct(self, item);
    }
    fn visit_path(&mut self, path: &'a syn::Path) {
        let name = self.name(path);
        if self.http && matches!(name.as_str(), "Html" | "ServeDir" | "ServeFile" | "Value") {
            self.errors.push((
                "A011",
                "API HTTP layer requires typed responses and cannot embed pages/static hosting",
            ));
        }
        if self.domain
            && matches!(
                name.as_str(),
                "serde" | "serde_json" | "Serialize" | "Deserialize"
            )
        {
            self.errors.push((
                "A012",
                "domain types cannot own transport/persistence serialization; use DTOs or records",
            ));
        }
        if self.http
            && matches!(
                name.as_str(),
                "from_slice" | "from_str" | "from_reader" | "from_bytes"
            )
            && path
                .segments
                .iter()
                .any(|s| s.ident == "serde_json" || s.ident == "serde_urlencoded")
        {
            self.errors.push((
                "A009",
                "HTTP inputs must pass through the validated extractor",
            ));
        }
        visit::visit_path(self, path);
    }
    fn visit_attribute(&mut self, attribute: &'a syn::Attribute) {
        if self.domain && attribute.path().is_ident("derive") {
            let parser = syn::punctuated::Punctuated::<syn::Path, syn::Token![,]>::parse_terminated;
            if let Ok(paths) = attribute.parse_args_with(parser) {
                if paths
                    .iter()
                    .any(|p| matches!(self.name(p).as_str(), "Serialize" | "Deserialize"))
                {
                    self.errors.push((
                        "A012",
                        "domain serialization derives belong on adapter records",
                    ));
                }
            }
        }
        visit::visit_attribute(self, attribute);
    }
    fn visit_macro(&mut self, item: &'a syn::Macro) {
        let name = self.name(&item.path);
        if self.http && name == "json" {
            self.errors.push((
                "A011",
                "fixed API responses must use declared response DTOs",
            ));
        }
        if self.http && matches!(name.as_str(), "include_str" | "include_bytes") {
            self.errors
                .push(("A011", "HTTP layer must not embed asset files"));
        }
        visit::visit_macro(self, item);
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    fn check(code: &str) -> Vec<(&'static str, &'static str)> {
        violations(&syn::parse_file(code).unwrap(), true, false)
    }
    #[test]
    fn raw_extractor_aliases_and_wrappers_are_rejected() {
        for code in [
            "async fn x(v: Json<RequestDto>) {}",
            "use axum::Json as Input; async fn x(v: Result<Input<R>, E>) {}",
            "type Input = axum::extract::Query<R>; async fn x(v: Input) {}",
            "async fn x(v: String) {}",
        ] {
            assert!(check(code).iter().any(|e| e.0 == "A009"), "{code}");
        }
        assert!(check("async fn x(v: Result<ValidatedJson<LoginRequest>, E>) -> Json<ResponseDto> { todo!() }").is_empty());
    }
    #[test]
    fn typed_api_and_domain_records_are_enforced() {
        assert!(check("fn x() { Json(serde_json::json!({})); }")
            .iter()
            .any(|e| e.0 == "A011"));
        assert!(check("fn x() -> Html<String> { todo!() }")
            .iter()
            .any(|e| e.0 == "A011"));
        let tree =
            syn::parse_file("#[derive(serde::Serialize)] struct Session { id:i64 }").unwrap();
        assert!(violations(&tree, false, true).iter().any(|e| e.0 == "A012"));
    }
}
