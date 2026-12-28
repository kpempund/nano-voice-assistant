//! The same WebSocket protocol as services/asr/serve.py: a client appends PCM16 audio while the
//! key is held and sends `commit` on release. See services/asr/README.md.

use std::sync::Arc;
use std::time::Instant;

use anyhow::Result;
use axum::extract::ws::{Message, WebSocket, WebSocketUpgrade};
use axum::extract::State;
use axum::response::Response;
use axum::routing::get;
use axum::{Json, Router};
use base64::prelude::{Engine as _, BASE64_STANDARD};
use serde_json::{json, Value};
use tokio::sync::Mutex;

use crate::engine::{Host, MODELS, SAMPLE_RATE};

const MIN_SAMPLES: usize = SAMPLE_RATE / 10; // shorter than this holds no speech

/// What the server needs from the recognizers; tests put a stand-in here.
pub trait Engine: Send + Sync + 'static {
    fn transcribe(&self, model: &str, samples: &[f32], boost: &[String]) -> Result<String>;
}

impl Engine for Host {
    fn transcribe(&self, model: &str, samples: &[f32], boost: &[String]) -> Result<String> {
        Host::transcribe(self, model, samples, boost)
    }
}

struct Server {
    models: Vec<String>,
    engine: Arc<dyn Engine>,
    turn: Mutex<()>, // one utterance at a time
}

pub fn router(models: Vec<String>, engine: Arc<dyn Engine>) -> Router {
    let server = Arc::new(Server {
        models,
        engine,
        turn: Mutex::new(()),
    });
    Router::new()
        .route("/health", get(health))
        .route("/v1/realtime", get(realtime))
        .with_state(server)
}

async fn health(State(server): State<Arc<Server>>) -> Json<Value> {
    Json(json!({"ok": true, "service": "asr", "models": server.models}))
}

async fn realtime(State(server): State<Arc<Server>>, ws: WebSocketUpgrade) -> Response {
    ws.protocols(["realtime"])
        .on_upgrade(|socket| talk(server, socket))
}

/// Ends when the client is gone, which is also why a failed send only ends it.
async fn talk(server: Arc<Server>, mut socket: WebSocket) {
    let mut session = Session {
        audio: Vec::new(),
        model: MODELS[0].0.to_string(),
        boost: Vec::new(),
    };
    let hello = json!({"type": "session.created", "session": {"models": server.models}});
    if send(&mut socket, hello).await.is_err() {
        return;
    }
    while let Some(Ok(message)) = socket.recv().await {
        let Message::Text(text) = message else {
            continue;
        };
        let reply = match session.handle(&server, &text, &mut socket).await {
            Ok(None) => continue,
            Ok(Some(event)) => event,
            Err(bad) => json!({
                "type": "error",
                "error": {"code": bad.code, "message": bad.message},
            }),
        };
        if send(&mut socket, reply).await.is_err() {
            return;
        }
    }
}

async fn send(socket: &mut WebSocket, event: Value) -> Result<(), axum::Error> {
    socket.send(Message::Text(event.to_string())).await
}

struct BadEvent {
    code: &'static str,
    message: String,
}

fn bad(code: &'static str, message: impl ToString) -> BadEvent {
    BadEvent {
        code,
        message: message.to_string(),
    }
}

struct Session {
    audio: Vec<f32>,
    model: String,
    boost: Vec<String>,
}

impl Session {
    /// The answer to one event, if it has one.
    async fn handle(
        &mut self,
        server: &Server,
        text: &str,
        socket: &mut WebSocket,
    ) -> Result<Option<Value>, BadEvent> {
        let event: Value = serde_json::from_str(text).map_err(|e| bad("server_error", e))?;
        match event["type"].as_str().unwrap_or_default() {
            "session.update" => {
                self.update(&event["session"]["audio"]["input"])?;
                check_loaded(&self.model, server)?; // kept: a commit must not use another one
                Ok(Some(json!({"type": "session.updated", "session": event["session"]})))
            }
            "input_audio_buffer.append" => {
                pcm16(&event["audio"], &mut self.audio)?;
                Ok(None)
            }
            "input_audio_buffer.commit" => {
                let committed = json!({"type": "input_audio_buffer.committed"});
                let samples = std::mem::take(&mut self.audio);
                // A client that is gone is noticed at the next send.
                let _ = send(socket, committed).await;
                check_loaded(&self.model, server)?;
                let transcript = self.transcribe(server, samples).await?;
                Ok(Some(json!({
                    "type": "conversation.item.input_audio_transcription.completed",
                    "transcript": transcript,
                })))
            }
            kind => Err(bad(
                "unsupported_event",
                format!("unsupported event type {kind:?}"),
            )),
        }
    }

    /// The format, model and boost words an update asks for; what it leaves out stays.
    fn update(&mut self, input: &Value) -> Result<(), BadEvent> {
        let format = &input["format"];
        let is_pcm = format["type"].is_null() || format["type"] == "audio/pcm";
        if !is_pcm || !(format["rate"].is_null() || format["rate"] == SAMPLE_RATE) {
            let message = format!("only audio/pcm at {SAMPLE_RATE} Hz is supported");
            return Err(bad("unsupported_audio_format", message));
        }
        let asked = &input["transcription"];
        let model = match &asked["model"] {
            Value::Null => self.model.clone(),
            Value::String(name) if MODELS.iter().any(|(known, _)| known == name) => name.clone(),
            other => return Err(bad("unknown_model", format!("unknown model {other}"))),
        };
        if !asked["boost"].is_null() {
            let words = asked["boost"].as_array().and_then(|words| {
                let words = words.iter().map(|w| w.as_str().map(String::from));
                words.collect::<Option<Vec<_>>>()
            });
            self.boost = words.ok_or_else(|| bad("invalid_boost", "boost must be a list of words"))?;
        }
        self.model = model;
        Ok(())
    }

    async fn transcribe(&self, server: &Server, samples: Vec<f32>) -> Result<String, BadEvent> {
        if samples.len() < MIN_SAMPLES {
            return Ok(String::new());
        }
        let _turn = server.turn.lock().await;
        let started = Instant::now();
        let seconds = samples.len() as f32 / SAMPLE_RATE as f32;
        let (engine, model, boost) = (server.engine.clone(), self.model.clone(), self.boost.clone());
        // On its own thread, so the server answers meanwhile; a panic there ends only this turn.
        let work = tokio::task::spawn_blocking(move || engine.transcribe(&model, &samples, &boost));
        let result = match work.await {
            Ok(result) => result.map_err(|error| format!("{error:#}")),
            Err(_) => Err("the recognizer crashed".to_string()),
        };
        match &result {
            Ok(_) => println!(
                "{} transcribed {seconds:.1} s of audio in {} ms",
                self.model,
                started.elapsed().as_millis()
            ),
            Err(error) => eprintln!("{} failed: {error}", self.model),
        }
        result.map_err(|error| bad("server_error", error))
    }
}

fn check_loaded(model: &str, server: &Server) -> Result<(), BadEvent> {
    if server.models.iter().any(|name| name == model) {
        return Ok(());
    }
    let message = format!("{model} is not installed; see services/asr-rs/README.md");
    Err(bad("model_unavailable", message))
}

fn pcm16(encoded: &Value, audio: &mut Vec<f32>) -> Result<(), BadEvent> {
    let bytes = encoded.as_str().and_then(|text| BASE64_STANDARD.decode(text).ok());
    let bytes = bytes.ok_or_else(|| bad("invalid_audio", "audio must be base64 PCM16"))?;
    if bytes.len() % 2 == 1 {
        let message = "PCM16 audio must have an even number of bytes";
        return Err(bad("invalid_audio", message));
    }
    let sample = |pair: &[u8]| f32::from(i16::from_le_bytes([pair[0], pair[1]])) / 32768.0;
    audio.extend(bytes.chunks_exact(2).map(sample));
    Ok(())
}
