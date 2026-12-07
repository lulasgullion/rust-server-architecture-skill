//! HTTP errors and request extraction; field policies belong to business DTOs.
mod validation;
use axum::{
    http::StatusCode,
    response::{IntoResponse, Response},
    Json,
};
use serde::Serialize;
use server_validation::FieldError;
pub use validation::{ValidatedForm, ValidatedJson, ValidatedQuery};

pub struct ApiError {
    status: StatusCode,
    code: &'static str,
    errors: Vec<FieldError>,
}
/// Lets application middleware render protocol failures with its request context.
#[derive(Clone, Copy)]
pub struct ErrorCode(pub &'static str);
#[derive(Serialize)]
struct ErrorBody {
    code: &'static str,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    errors: Vec<FieldError>,
}
impl ApiError {
    pub fn new(status: StatusCode, code: &'static str) -> Self {
        Self {
            status,
            code,
            errors: Vec::new(),
        }
    }
    pub fn validation(errors: Vec<FieldError>) -> Self {
        Self {
            status: StatusCode::BAD_REQUEST,
            code: "VALIDATION_ERROR",
            errors,
        }
    }
}
impl IntoResponse for ApiError {
    fn into_response(self) -> Response {
        let mut response = (
            self.status,
            Json(ErrorBody {
                code: self.code,
                errors: self.errors,
            }),
        )
            .into_response();
        response.extensions_mut().insert(ErrorCode(self.code));
        response
    }
}
