//! Runtime lifecycle. Task drain deadlines belong to application shutdown policy.
pub async fn shutdown_signal() {
    #[cfg(unix)]
    {
        match tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate()) {
            Ok(mut terminate) => {
                tokio::select! {
                    result = tokio::signal::ctrl_c() => {
                        if let Err(error) = result { eprintln!("shutdown signal error: {error}"); }
                    }
                    _ = terminate.recv() => {}
                }
            }
            Err(error) => eprintln!("cannot install termination handler: {error}"),
        }
    }
    #[cfg(not(unix))]
    if let Err(error) = tokio::signal::ctrl_c().await {
        eprintln!("shutdown signal error: {error}");
    }
}
