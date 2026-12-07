pub fn router() -> axum::Router {
    let catalog = crate::modules::catalog::CatalogService::new();
    crate::http::router(catalog)
}
