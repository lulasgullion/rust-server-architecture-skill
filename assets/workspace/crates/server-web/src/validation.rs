use crate::ApiError;
use axum::{
    extract::Query,
    extract::{FromRequest, FromRequestParts, Request},
    http::{request::Parts, StatusCode},
    Form, Json,
};
use serde::de::DeserializeOwned;
use server_validation::RequestInput;

pub struct ValidatedJson<T>(pub T);
pub struct ValidatedForm<T>(pub T);
pub struct ValidatedQuery<T>(pub T);

fn body_error(status: StatusCode) -> ApiError {
    match status {
        StatusCode::PAYLOAD_TOO_LARGE => {
            ApiError::new(StatusCode::PAYLOAD_TOO_LARGE, "PAYLOAD_TOO_LARGE")
        }
        StatusCode::UNSUPPORTED_MEDIA_TYPE => {
            ApiError::new(StatusCode::UNSUPPORTED_MEDIA_TYPE, "UNSUPPORTED_MEDIA_TYPE")
        }
        _ => ApiError::new(StatusCode::BAD_REQUEST, "BAD_REQUEST"),
    }
}
impl<S, T> FromRequest<S> for ValidatedJson<T>
where
    S: Send + Sync,
    T: DeserializeOwned + RequestInput + Send,
{
    type Rejection = ApiError;
    async fn from_request(request: Request, state: &S) -> Result<Self, Self::Rejection> {
        let Json(json) = Json::<server_validation::StrictJson>::from_request(request, state)
            .await
            .map_err(|e| body_error(e.status()))?;
        if !json.0.is_object() {
            return Err(body_error(StatusCode::BAD_REQUEST));
        }
        let body: T = serde_json::from_value(json.0)
            .map_err(|_| ApiError::new(StatusCode::BAD_REQUEST, "VALIDATION_ERROR"))?;
        body.into_validated()
            .map(Self)
            .map_err(ApiError::validation)
    }
}
impl<S, T> FromRequest<S> for ValidatedForm<T>
where
    S: Send + Sync,
    T: DeserializeOwned + RequestInput + Send,
{
    type Rejection = ApiError;
    async fn from_request(request: Request, state: &S) -> Result<Self, Self::Rejection> {
        let Form(body) = Form::<T>::from_request(request, state)
            .await
            .map_err(|e| body_error(e.status()))?;
        body.into_validated()
            .map(Self)
            .map_err(ApiError::validation)
    }
}
impl<S, T> FromRequestParts<S> for ValidatedQuery<T>
where
    S: Send + Sync,
    T: DeserializeOwned + RequestInput + Send,
{
    type Rejection = ApiError;
    async fn from_request_parts(parts: &mut Parts, state: &S) -> Result<Self, Self::Rejection> {
        let Query(body) = Query::<T>::from_request_parts(parts, state)
            .await
            .map_err(|_| ApiError::new(StatusCode::BAD_REQUEST, "BAD_REQUEST"))?;
        body.into_validated()
            .map(Self)
            .map_err(ApiError::validation)
    }
}
