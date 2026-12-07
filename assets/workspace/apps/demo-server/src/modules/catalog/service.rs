use super::{CatalogError, Sku};

#[derive(Clone)]
pub struct CatalogService;

impl CatalogService {
    pub fn new() -> Self {
        Self
    }

    pub fn validate_sku(&self, input: &str) -> Result<Sku, CatalogError> {
        Sku::parse(input)
    }
}
