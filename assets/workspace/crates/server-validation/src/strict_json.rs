use serde::de::{self, DeserializeSeed, MapAccess, SeqAccess, Visitor};
use serde_json::Value;
use std::fmt;

/// Parse untrusted JSON without ambiguous keys or allocating deeply nested trees.
/// Callers impose their own byte limit before calling this protocol-neutral parser.
pub fn strict_json(bytes: &[u8]) -> Result<Value, serde_json::Error> {
    serde_json::from_slice::<StrictJson>(bytes).map(|json| json.0)
}

/// Shared parsing policy for JSON extractors and non-HTTP adapters.
pub struct StrictJson(pub Value);

impl<'de> serde::Deserialize<'de> for StrictJson {
    fn deserialize<D: de::Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        Checked { depth: 0 }.deserialize(deserializer).map(Self)
    }
}

#[derive(Clone, Copy)]
struct Checked {
    depth: usize,
}
impl<'de> DeserializeSeed<'de> for Checked {
    type Value = Value;
    fn deserialize<D: de::Deserializer<'de>>(self, deserializer: D) -> Result<Value, D::Error> {
        if self.depth > 8 {
            return Err(de::Error::custom("JSON depth limit"));
        }
        deserializer.deserialize_any(self)
    }
}
impl<'de> Visitor<'de> for Checked {
    type Value = Value;
    fn expecting(&self, formatter: &mut fmt::Formatter) -> fmt::Result {
        formatter.write_str("bounded JSON with unique keys")
    }
    fn visit_bool<E: de::Error>(self, value: bool) -> Result<Value, E> {
        Ok(Value::Bool(value))
    }
    fn visit_i64<E: de::Error>(self, value: i64) -> Result<Value, E> {
        Ok(value.into())
    }
    fn visit_u64<E: de::Error>(self, value: u64) -> Result<Value, E> {
        Ok(value.into())
    }
    fn visit_f64<E: de::Error>(self, value: f64) -> Result<Value, E> {
        serde_json::Number::from_f64(value)
            .map(Value::Number)
            .ok_or_else(|| E::custom("JSON number"))
    }
    fn visit_str<E: de::Error>(self, value: &str) -> Result<Value, E> {
        Ok(Value::String(value.into()))
    }
    fn visit_string<E: de::Error>(self, value: String) -> Result<Value, E> {
        Ok(Value::String(value))
    }
    fn visit_unit<E: de::Error>(self) -> Result<Value, E> {
        Ok(Value::Null)
    }
    fn visit_none<E: de::Error>(self) -> Result<Value, E> {
        Ok(Value::Null)
    }
    fn visit_seq<A: SeqAccess<'de>>(self, mut access: A) -> Result<Value, A::Error> {
        let mut values = Vec::new();
        while let Some(value) = access.next_element_seed(Checked {
            depth: self.depth + 1,
        })? {
            if values.len() >= 10000 {
                return Err(de::Error::custom("JSON array limit"));
            }
            values.push(value);
        }
        Ok(Value::Array(values))
    }
    fn visit_map<A: MapAccess<'de>>(self, mut access: A) -> Result<Value, A::Error> {
        let mut values = serde_json::Map::new();
        while let Some(key) = access.next_key::<String>()? {
            // Keys are already unescaped: "code" and "\u0063ode" collide too.
            if values.contains_key(&key) {
                return Err(de::Error::custom("duplicate JSON key"));
            }
            if values.len() >= 10000 {
                return Err(de::Error::custom("JSON object limit"));
            }
            let value = access.next_value_seed(Checked {
                depth: self.depth + 1,
            })?;
            values.insert(key, value);
        }
        Ok(Value::Object(values))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn security_json_duplicate_keys_are_rejected_at_every_level() {
        for value in [
            r#"{"code":"bad","code":"good"}"#,
            r#"{"code":"same","code":"same"}"#,
            r#"{"code":"bad","\u0063ode":"good"}"#,
            r#"{"nested":{"allowed":false,"allowed":true}}"#,
            r#"[{"key":1,"key":2}]"#,
        ] {
            assert!(strict_json(value.as_bytes()).is_err());
        }
        assert!(strict_json(br#"[{"key":1},{"key":2}]"#).is_ok());
    }

    #[test]
    fn security_json_depth_is_rejected_before_parsing_deeper_values() {
        let valid = format!("{}0{}", "[".repeat(8), "]".repeat(8));
        assert!(strict_json(valid.as_bytes()).is_ok());
        let invalid = format!("{}0{}", "[".repeat(9), "]".repeat(9));
        assert!(strict_json(invalid.as_bytes()).is_err());
        // An unterminated string at level 9 must not be parsed or allocated.
        let deep = format!("{}\"{}", "[".repeat(9), "x".repeat(50000));
        let error = strict_json(deep.as_bytes()).unwrap_err();
        assert!(error.to_string().contains("depth limit"));
        assert!(error.column() <= 10);
    }

    #[test]
    fn security_json_collection_limits_and_trailing_data_are_rejected() {
        let array = format!("[{}]", vec!["0"; 10000].join(","));
        assert!(strict_json(array.as_bytes()).is_ok());
        assert!(strict_json(array.replace("]", ",0]").as_bytes()).is_err());
        let members: Vec<_> = (0..10001).map(|i| format!("\"k{i}\":0")).collect();
        assert!(strict_json(format!("{{{}}}", members.join(",")).as_bytes()).is_err());
        for invalid in [
            b"{}{}".as_slice(),
            b"{\"n\":1e999}",
            b"{\"n\":NaN}",
            b"\xff",
        ] {
            assert!(strict_json(invalid).is_err());
        }
    }
}
