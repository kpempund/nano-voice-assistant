//! nano-asr --models <dir> [--port 8000]

use std::path::PathBuf;
use std::sync::Arc;

use anyhow::{bail, Context, Result};
use nano_asr::engine::{threads, Host};
use nano_asr::server::router;

struct Args {
    models: PathBuf,
    port: u16,
}

fn parse(mut args: impl Iterator<Item = String>) -> Result<Args> {
    let (mut models, mut port) = (None, 8000);
    while let Some(name) = args.next() {
        let value = args.next().with_context(|| format!("{name} needs a value"))?;
        match name.as_str() {
            "--models" => models = Some(PathBuf::from(value)),
            "--port" => port = value.parse().context("--port must be a number")?,
            _ => bail!("unknown argument {name}"),
        }
    }
    let models = models.context("usage: nano-asr --models <dir> [--port 8000]")?;
    Ok(Args { models, port })
}

#[tokio::main(worker_threads = 2)]
async fn main() -> Result<()> {
    let args = parse(std::env::args().skip(1))?;
    typhoon_asr::pool::init(threads());
    let host = Host::new(&args.models)?;
    // Before the port opens, so that an open port means it can transcribe.
    if let Some(model) = host.remembered() {
        host.transcribe(&model, &[0.0; 1600], &[])?;
    }
    let app = router(host.installed(), Arc::new(host));
    let listener = tokio::net::TcpListener::bind(("127.0.0.1", args.port)).await?;
    println!("listening on 127.0.0.1:{}", args.port);
    axum::serve(listener, app).await?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_its_arguments() {
        let parse = |text: &str| parse(text.split_whitespace().map(String::from));
        let args = parse("--models D:/m --port 8010").unwrap();
        assert_eq!((args.models, args.port), (PathBuf::from("D:/m"), 8010));
        assert_eq!(parse("--models m").unwrap().port, 8000);
        for bad in ["", "--port 1", "--models", "--models m --port x", "--what 1"] {
            assert!(parse(bad).is_err(), "{bad}");
        }
    }
}
