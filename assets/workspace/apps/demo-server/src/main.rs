mod bootstrap;
mod http;
mod modules;

use std::{env::VarError, net::SocketAddr};

fn bind_address(value: Result<String, VarError>) -> Result<SocketAddr, Box<dyn std::error::Error>> {
    match value {
        Ok(address) => Ok(address.parse()?),
        Err(VarError::NotPresent) => Ok(SocketAddr::from(([127, 0, 0, 1], 8090))),
        Err(error) => Err(error.into()),
    }
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let address = bind_address(std::env::var("SERVICE_BIND_ADDR"))?;
    let router = bootstrap::router();
    let listener = tokio::net::TcpListener::bind(address).await?;
    println!("Listening on {}", listener.local_addr()?);
    axum::serve(listener, router)
        .with_graceful_shutdown(server_runtime::shutdown_signal())
        .await?;
    eprintln!("shutdown=complete");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bind_configuration_is_typed_and_fails_closed() {
        assert_eq!(
            bind_address(Err(VarError::NotPresent)).unwrap().to_string(),
            "127.0.0.1:8090"
        );
        for valid in ["127.0.0.1:0", "[::1]:8443"] {
            assert_eq!(bind_address(Ok(valid.into())).unwrap().to_string(), valid);
        }
        for bad in ["", "localhost", "127.0.0.1:65536", "invalid:42"] {
            assert!(bind_address(Ok(bad.into())).is_err());
        }
        assert!(bind_address(Err(VarError::NotUnicode("x".into()))).is_err());
    }
}
