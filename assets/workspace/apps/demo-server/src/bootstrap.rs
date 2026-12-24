pub fn router() -> axum::Router {
    crate::http::router(axum::Router::new())
}
