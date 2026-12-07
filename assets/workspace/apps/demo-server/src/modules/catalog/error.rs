#[derive(Debug, thiserror::Error)]
pub enum CatalogError {
    #[error("invalid SKU")]
    InvalidSku,
}
