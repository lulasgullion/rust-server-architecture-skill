use serde::{Deserialize, Serialize};
use server_validation::{trim_bounded, FieldError, Normalize};

#[derive(Deserialize, garde::Validate)]
#[serde(deny_unknown_fields)]
pub(super) struct ValidateRequest {
    #[garde(length(bytes, min = 1, max = 32), pattern(r"\A[A-Z0-9-]+\z"))]
    pub sku: String,
}
impl Normalize for ValidateRequest {
    fn normalize(&mut self) -> Result<(), Vec<FieldError>> {
        trim_bounded("/sku", &mut self.sku, 128)
    }
}

#[derive(Serialize)]
pub(super) struct ValidateResponse {
    pub sku: String,
}

#[cfg(test)]
mod tests {
    use super::*;
    use server_validation::RequestInput;
    #[test]
    fn dto_normalizes_and_validates_before_the_use_case() {
        let request = |sku: &str| ValidateRequest { sku: sku.into() };
        assert_eq!(request(" A-12 ").into_validated().unwrap().sku, "A-12");
        for value in [
            "",
            "abc",
            "A/../../B",
            &"A".repeat(33),
            &(" ".repeat(129) + "A"),
        ] {
            let errors = request(value).into_validated().err().unwrap();
            assert_eq!(errors[0].path, "/sku");
        }
    }
}
