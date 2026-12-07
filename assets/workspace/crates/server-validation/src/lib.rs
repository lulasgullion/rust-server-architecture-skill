mod strict_json;
pub use strict_json::{strict_json, StrictJson};

use serde::Serialize;

#[derive(Debug, Serialize)]
pub struct FieldError {
    pub path: String,
    pub code: &'static str,
    pub message: &'static str,
}

/// Implement beside the DTO. The default deliberately changes no fields.
pub trait Normalize {
    fn normalize(&mut self) -> Result<(), Vec<FieldError>> {
        Ok(())
    }
}

pub trait RequestInput: Sized {
    fn into_validated(self) -> Result<Self, Vec<FieldError>>;
}
impl<T: Normalize + garde::Validate<Context = ()>> RequestInput for T {
    fn into_validated(mut self) -> Result<Self, Vec<FieldError>> {
        self.normalize()?;
        self.validate().map_err(|report| {
            // Do not serialize validator messages or values: a custom rule may include secrets.
            let mut errors: Vec<_> = report
                .into_inner()
                .into_iter()
                .map(|(path, _)| FieldError {
                    path: format!("/{path}"),
                    code: "INVALID_VALUE",
                    message: "字段不符合验证规则",
                })
                .collect();
            errors.sort_by(|a, b| a.path.cmp(&b.path));
            errors.dedup_by(|a, b| a.path == b.path);
            errors.truncate(100);
            errors
        })?;
        Ok(self)
    }
}

/// Limit the raw input before allocating its normalized representation.
pub fn trim_bounded(
    path: &str,
    value: &mut String,
    max_raw_bytes: usize,
) -> Result<(), Vec<FieldError>> {
    if value.len() > max_raw_bytes {
        return Err(vec![FieldError {
            path: path.into(),
            code: "TOO_LONG",
            message: "输入字节数过多",
        }]);
    }
    *value = value.trim().to_owned();
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[derive(garde::Validate)]
    struct Item {
        #[garde(range(min = 1, max = 10))]
        quantity: u32,
    }
    #[derive(garde::Validate)]
    struct Request {
        #[garde(length(min = 1, max = 4), dive)]
        items: Vec<Item>,
    }
    impl Normalize for Request {}

    #[test]
    fn nested_validation_preserves_indexed_field_paths() {
        let result = Request {
            items: vec![Item { quantity: 2 }, Item { quantity: 0 }],
        }
        .into_validated();
        let errors = result.err().unwrap();
        assert_eq!(errors.len(), 1);
        assert_eq!(errors[0].path, "/items[1].quantity");
        assert!(Request {
            items: vec![Item { quantity: 3 }]
        }
        .into_validated()
        .is_ok());
    }
    #[test]
    fn raw_limit_precedes_whitespace_removal() {
        let mut value = " ".repeat(129) + "demo";
        assert!(trim_bounded("/username", &mut value, 128).is_err());
        assert!(value.starts_with(' '));
    }
    #[derive(garde::Validate)]
    struct SecretInput {
        #[garde(custom(|value: &str, _: &()| Err::<(), _>(garde::Error::new(value))))]
        password: String,
    }
    impl Normalize for SecretInput {}
    #[test]
    fn custom_validator_messages_cannot_leak_secrets() {
        let errors = SecretInput {
            password: "secret-from-custom-validator".into(),
        }
        .into_validated()
        .err()
        .unwrap();
        assert_eq!(errors[0].message, "字段不符合验证规则");
        assert_eq!(errors[0].code, "INVALID_VALUE");
    }
}
