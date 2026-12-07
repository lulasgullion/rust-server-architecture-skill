mod dto;
use super::CatalogService;
use crate::http::{RequestId, Success};
use axum::{extract::State, http::StatusCode, routing::post, Extension, Json, Router};
use dto::{ValidateRequest, ValidateResponse};
use server_web::{ApiError, ValidatedJson};

pub(crate) fn router(service: CatalogService) -> Router {
    Router::new()
        .route("/sku/validate", post(validate))
        .with_state(service)
}

async fn validate(
    State(service): State<CatalogService>,
    Extension(id): Extension<RequestId>,
    ValidatedJson(input): ValidatedJson<ValidateRequest>,
) -> Result<Json<Success<ValidateResponse>>, ApiError> {
    let sku = service
        .validate_sku(&input.sku)
        .map_err(|_| ApiError::new(StatusCode::UNPROCESSABLE_ENTITY, "INVALID_SKU"))?;
    Ok(id.success(ValidateResponse {
        sku: sku.as_str().to_owned(),
    }))
}
