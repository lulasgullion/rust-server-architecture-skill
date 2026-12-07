mod bootstrap;
mod http;
mod modules;

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let router = bootstrap::router();
    let address = match std::env::var("SERVICE_BIND_ADDR") {
        Ok(address) => address.parse::<std::net::SocketAddr>()?,
        Err(std::env::VarError::NotPresent) => std::net::SocketAddr::from(([127, 0, 0, 1], 8090)),
        Err(error) => return Err(error.into()),
    };
    let listener = tokio::net::TcpListener::bind(address).await?;
    println!("Listening on {}", listener.local_addr()?);
    axum::serve(listener, router)
        .with_graceful_shutdown(server_runtime::shutdown_signal())
        .await?;
    Ok(())
}
