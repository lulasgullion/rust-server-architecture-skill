use axum::{
    extract::Request,
    http::{header, HeaderValue, StatusCode},
    middleware::{self, Next},
    response::{IntoResponse, Response},
    routing::get,
    Extension, Json, Router,
};
use serde::Serialize;
use server_web::ErrorCode;
use uuid::Uuid;

#[derive(Clone)]
pub(crate) struct RequestId(String);

#[derive(Serialize)]
pub(crate) struct Success<T> {
    code: &'static str,
    message: &'static str,
    data: T,
    request_id: String,
}

impl RequestId {
    pub(crate) fn success<T>(self, data: T) -> Json<Success<T>> {
        Json(Success {
            code: "OK",
            message: "OK",
            data,
            request_id: self.0,
        })
    }
}

#[derive(Serialize)]
struct Failure<'a> {
    code: &'static str,
    message: &'static str,
    request_id: &'a str,
}

async fn protocol(mut request: Request, next: Next) -> Response {
    let id = Uuid::new_v4().to_string();
    request.extensions_mut().insert(RequestId(id.clone()));
    let mut response = next.run(request).await;
    let status = response.status();
    eprintln!("request_id={id} status={}", status.as_u16());
    if status.is_client_error() || status.is_server_error() {
        let code = response
            .extensions()
            .get::<ErrorCode>()
            .map(|error| error.0)
            .unwrap_or(match status {
                StatusCode::NOT_FOUND => "NOT_FOUND",
                StatusCode::METHOD_NOT_ALLOWED => "METHOD_NOT_ALLOWED",
                _ => "REQUEST_FAILED",
            });
        let error = Json(Failure {
            code,
            message: status.canonical_reason().unwrap_or("Request failed"),
            request_id: &id,
        })
        .into_response();
        *response.body_mut() = error.into_body();
        response.headers_mut().remove(header::CONTENT_LENGTH);
        response.headers_mut().insert(
            header::CONTENT_TYPE,
            HeaderValue::from_static("application/json"),
        );
    }
    response.headers_mut().insert(
        "x-request-id",
        HeaderValue::from_str(&id).expect("UUID is ASCII"),
    );
    response
        .headers_mut()
        .insert(header::CACHE_CONTROL, HeaderValue::from_static("no-store"));
    response
}

#[derive(Serialize)]
struct HealthResponse {
    status: &'static str,
}

async fn health(Extension(id): Extension<RequestId>) -> Json<Success<HealthResponse>> {
    id.success(HealthResponse { status: "ok" })
}

pub fn router(routes: Router) -> Router {
    routes
        .route("/health", get(health))
        .layer(axum::extract::DefaultBodyLimit::max(4096))
        .layer(middleware::from_fn(protocol))
}

#[cfg(test)]
mod tests {
    use super::*;
    use axum::{
        body::{to_bytes, Body},
        routing::post,
    };
    use serde::Deserialize;
    use server_validation::{trim_bounded, FieldError, Normalize, RequestInput};
    use server_web::ValidatedJson;
    use tower::ServiceExt;

    #[derive(Deserialize, garde::Validate)]
    #[serde(deny_unknown_fields)]
    struct ProbeRequest {
        #[garde(length(min = 1, max = 20))]
        value: String,
    }
    impl Normalize for ProbeRequest {
        fn normalize(&mut self) -> Result<(), Vec<FieldError>> {
            trim_bounded("/value", &mut self.value, 128)
        }
    }

    async fn probe(
        Extension(id): Extension<RequestId>,
        ValidatedJson(body): ValidatedJson<ProbeRequest>,
    ) -> Json<Success<String>> {
        id.success(body.value)
    }

    #[test]
    fn probe_validates_normalized_input_and_limits_raw_bytes() {
        let request = |value: &str| ProbeRequest {
            value: value.into(),
        };
        assert_eq!(request(" ok ").into_validated().unwrap().value, "ok");
        for value in ["", "  ", &"a".repeat(21), &(" ".repeat(129) + "ok")] {
            let errors = request(value).into_validated().err().unwrap();
            assert_eq!(errors[0].path, "/value");
        }
    }

    #[tokio::test]
    async fn default_router_serves_health_without_test_routes() {
        let app = crate::bootstrap::router();
        for (method, path, status) in [
            ("GET", "/health", 200),
            ("POST", "/health", 405),
            ("POST", "/v1/probe", 404),
        ] {
            let req = Request::builder()
                .method(method)
                .uri(path)
                .body(Body::empty())
                .unwrap();
            let response = app.clone().oneshot(req).await.unwrap();
            assert_eq!(response.status().as_u16(), status);
            let id = response.headers()["x-request-id"]
                .to_str()
                .unwrap()
                .to_owned();
            let bytes = to_bytes(response.into_body(), 4096).await.unwrap();
            let json: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
            assert_eq!(json["request_id"], id);
            if status == 200 {
                assert_eq!(json["code"], "OK");
                assert_eq!(json["data"]["status"], "ok");
            } else {
                assert!(json.get("data").is_none());
            }
        }
    }

    #[tokio::test]
    async fn protocol_covers_normal_and_early_responses() {
        let router = router(Router::new().route("/v1/probe", post(probe)));
        let oversized = "x".repeat(4097);
        for (uri, method, media, body, status, code) in [
            (
                "/v1/probe",
                "POST",
                "application/json",
                r#"{"value":" ok "}"#,
                200,
                "OK",
            ),
            (
                "/v1/probe",
                "POST",
                "application/json",
                r#"{"value":""}"#,
                400,
                "VALIDATION_ERROR",
            ),
            (
                "/v1/probe",
                "POST",
                "application/json",
                r#"{"value":"a","value":"b"}"#,
                400,
                "BAD_REQUEST",
            ),
            (
                "/v1/probe",
                "POST",
                "application/json",
                oversized.as_str(),
                413,
                "PAYLOAD_TOO_LARGE",
            ),
            (
                "/v1/probe",
                "POST",
                "text/plain",
                "ok",
                415,
                "UNSUPPORTED_MEDIA_TYPE",
            ),
            ("/missing", "GET", "application/json", "", 404, "NOT_FOUND"),
            (
                "/v1/probe",
                "GET",
                "application/json",
                "",
                405,
                "METHOD_NOT_ALLOWED",
            ),
        ] {
            let req = Request::builder()
                .uri(uri)
                .method(method)
                .header(header::CONTENT_TYPE, media)
                .header("x-request-id", "client-input")
                .body(Body::from(body.to_owned()))
                .unwrap();
            let response = router.clone().oneshot(req).await.unwrap();
            assert_eq!(response.status().as_u16(), status);
            let id = response.headers()["x-request-id"]
                .to_str()
                .unwrap()
                .to_owned();
            assert!(Uuid::parse_str(&id).is_ok());
            assert_eq!(response.headers()[header::CACHE_CONTROL], "no-store");
            if status == 405 {
                assert!(response.headers().contains_key(header::ALLOW));
            }
            let bytes = to_bytes(response.into_body(), 4096).await.unwrap();
            let json: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
            assert_eq!(json["code"], code);
            assert_eq!(json["request_id"], id);
            if status == 200 {
                assert_eq!(json["data"], "ok");
            } else {
                assert!(json.get("data").is_none());
            }
        }
    }
}
