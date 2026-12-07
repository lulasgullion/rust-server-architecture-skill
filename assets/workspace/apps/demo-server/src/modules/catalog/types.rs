use super::CatalogError;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Sku(String);

impl Sku {
    pub fn parse(input: &str) -> Result<Self, CatalogError> {
        // Core identity invariants also protect calls that do not use HTTP DTOs.
        if input.is_empty()
            || input.len() > 32
            || !input
                .bytes()
                .all(|b| b.is_ascii_uppercase() || b.is_ascii_digit() || b == b'-')
        {
            return Err(CatalogError::InvalidSku);
        }
        Ok(Self(input.to_owned()))
    }

    pub fn as_str(&self) -> &str {
        &self.0
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn enforces_the_invariant_at_construction() {
        assert_eq!(Sku::parse("A-12").unwrap().as_str(), "A-12");
        assert!(Sku::parse(" A-12 ").is_err());
        assert!(Sku::parse("abc").is_err());
        assert!(Sku::parse(&"A".repeat(33)).is_err());
        assert!(Sku::parse("A/../../B").is_err());
    }
}
