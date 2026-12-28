//! The protocol of services/asr/test_server.py, over a real socket and with a stand-in engine.

use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use anyhow::{bail, Result};
use base64::prelude::{Engine as _, BASE64_STANDARD};
use futures_util::{SinkExt, StreamExt};
use nano_asr::server::{router, Engine};
use serde_json::{json, Value};
use tokio::net::TcpStream;
use tokio_tungstenite::tungstenite::client::IntoClientRequest;
use tokio_tungstenite::tungstenite::Message;
use tokio_tungstenite::{connect_async, MaybeTlsStream, WebSocketStream};

const COMPLETED: &str = "conversation.item.input_audio_transcription.completed";

#[derive(Default)]
struct Fake {
    calls: Mutex<Vec<(String, Vec<f32>, Vec<String>)>>,
    running: AtomicUsize,
    overlapped: AtomicUsize,
    slow: Duration,
}

impl Engine for Fake {
    fn transcribe(&self, model: &str, samples: &[f32], boost: &[String]) -> Result<String> {
        if self.running.fetch_add(1, Ordering::SeqCst) > 0 {
            self.overlapped.fetch_add(1, Ordering::SeqCst);
        }
        thread::sleep(self.slow);
        self.running.fetch_sub(1, Ordering::SeqCst);
        let call = (model.to_string(), samples.to_vec(), boost.to_vec());
        self.calls.lock().unwrap().push(call);
        match boost.first().map(String::as_str) {
            Some("fail") => bail!("out of memory"),
            Some("panic") => panic!("a bug in the engine"),
            _ => Ok(format!("พรุ่งนี้มีประชุมไหม {model}")),
        }
    }
}

async fn serve(models: &[&str], engine: Fake) -> (Arc<Fake>, String) {
    let engine = Arc::new(engine);
    let app = router(models.iter().map(|m| m.to_string()).collect(), engine.clone());
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = listener.local_addr().unwrap().to_string();
    tokio::spawn(async move { axum::serve(listener, app).await });
    (engine, address)
}

struct Client(WebSocketStream<MaybeTlsStream<TcpStream>>);

impl Client {
    async fn connect(address: &str) -> Client {
        let mut request = format!("ws://{address}/v1/realtime").into_client_request().unwrap();
        let protocol = "realtime".parse().unwrap();
        request.headers_mut().insert("sec-websocket-protocol", protocol);
        let (socket, response) = connect_async(request).await.unwrap();
        assert_eq!(response.headers()["sec-websocket-protocol"], "realtime");
        let mut client = Client(socket);
        assert_eq!(client.receive().await["type"], "session.created");
        client
    }

    async fn send(&mut self, event: Value) {
        self.0.send(Message::Text(event.to_string())).await.unwrap();
    }

    async fn receive(&mut self) -> Value {
        let message = self.0.next().await.unwrap().unwrap();
        serde_json::from_str(message.to_text().unwrap()).unwrap()
    }

    async fn append(&mut self, value: i16, count: usize) {
        let bytes: Vec<u8> = std::iter::repeat_n(value.to_le_bytes(), count).flatten().collect();
        let audio = BASE64_STANDARD.encode(bytes);
        self.send(json!({"type": "input_audio_buffer.append", "audio": audio})).await;
    }

    async fn update(&mut self, transcription: Value) -> Value {
        let input = json!({
            "format": {"type": "audio/pcm", "rate": 16000}, "transcription": transcription,
        });
        self.send(json!({"type": "session.update", "session": {"audio": {"input": input}}})).await;
        self.receive().await
    }

    async fn commit(&mut self) -> Value {
        self.send(json!({"type": "input_audio_buffer.commit"})).await;
        assert_eq!(self.receive().await["type"], "input_audio_buffer.committed");
        self.receive().await
    }
}

fn code(event: &Value) -> &str {
    assert_eq!(event["type"], "error", "{event}");
    event["error"]["code"].as_str().unwrap()
}

#[tokio::test]
async fn health() {
    let (_, address) = serve(&["typhoon"], Fake::default()).await;
    let reply = reqwest::get(format!("http://{address}/health")).await.unwrap();
    let expected = json!({"ok": true, "service": "asr", "models": ["typhoon"]});
    assert_eq!(reply.json::<Value>().await.unwrap(), expected);
}

#[tokio::test]
async fn the_whole_utterance_is_transcribed_once_on_commit() {
    let (engine, address) = serve(&["typhoon"], Fake::default()).await;
    let mut client = Client::connect(&address).await;
    client.append(16384, 1600).await;
    client.append(-16384, 3200).await;
    let done = client.commit().await;
    assert_eq!(done["type"], COMPLETED);
    assert_eq!(done["transcript"], "พรุ่งนี้มีประชุมไหม typhoon");
    let calls = engine.calls.lock().unwrap();
    let expected = [vec![0.5; 1600], vec![-0.5; 3200]].concat();
    assert_eq!(*calls, [("typhoon".to_string(), expected, vec![])]);
}

#[tokio::test]
async fn audio_under_100_ms_is_an_empty_transcript_without_running_the_model() {
    let (engine, address) = serve(&["typhoon"], Fake::default()).await;
    let mut client = Client::connect(&address).await;
    client.append(100, 1599).await;
    assert_eq!(client.commit().await["transcript"], "");
    assert_eq!(client.commit().await["transcript"], "");
    assert!(engine.calls.lock().unwrap().is_empty());
}

#[tokio::test]
async fn bad_events_are_refused_and_the_connection_stays() {
    let (_, address) = serve(&["typhoon"], Fake::default()).await;
    let mut client = Client::connect(&address).await;
    let rate = json!({"audio": {"input": {"format": {"type": "audio/pcm", "rate": 24000}}}});
    let append = "input_audio_buffer.append";
    for (event, expected) in [
        (json!({"type": "session.update", "session": rate}), "unsupported_audio_format"),
        (json!({"type": append, "audio": "not base64!"}), "invalid_audio"),
        (json!({"type": append, "audio": "AAAA"}), "invalid_audio"), // 3 bytes
        (json!({"type": append}), "invalid_audio"),
        (json!({"type": "response.create"}), "unsupported_event"),
    ] {
        client.send(event).await;
        assert_eq!(code(&client.receive().await), expected);
    }
    client.0.send(Message::Text("{".into())).await.unwrap();
    assert_eq!(code(&client.receive().await), "server_error");
    client.append(100, 3200).await;
    assert_eq!(client.commit().await["type"], COMPLETED);
}

#[tokio::test]
async fn the_session_picks_the_model_and_its_boost_words() {
    let (engine, address) = serve(&["typhoon", "poopeyasr"], Fake::default()).await;
    let mut client = Client::connect(&address).await;
    let choice = json!({"model": "poopeyasr", "boost": ["ภูมิ", "spotify"]});
    assert_eq!(client.update(choice).await["type"], "session.updated");
    client.append(100, 3200).await;
    client.commit().await;
    let calls = engine.calls.lock().unwrap();
    assert_eq!((calls[0].0.as_str(), &calls[0].2), ("poopeyasr", &vec!["ภูมิ".into(), "spotify".into()]));
}

#[tokio::test]
async fn a_model_that_is_not_there_is_refused_and_not_replaced() {
    let (engine, address) = serve(&["typhoon"], Fake::default()).await;
    let mut client = Client::connect(&address).await;
    assert_eq!(code(&client.update(json!({"model": "poopeyasr"})).await), "model_unavailable");
    client.append(100, 3200).await;
    assert_eq!(code(&client.commit().await), "model_unavailable");
    assert!(engine.calls.lock().unwrap().is_empty());
}

#[tokio::test]
async fn an_unknown_model_or_a_wrong_boost_is_refused() {
    let (_, address) = serve(&["typhoon"], Fake::default()).await;
    let mut client = Client::connect(&address).await;
    assert_eq!(code(&client.update(json!({"model": "whisper"})).await), "unknown_model");
    for wrong in [json!("x"), json!([1]), json!({"a": 1})] {
        let reply = client.update(json!({"model": "typhoon", "boost": wrong})).await;
        assert_eq!(code(&reply), "invalid_boost");
    }
}

#[tokio::test]
async fn a_failed_or_crashed_utterance_does_not_end_the_next() {
    let (_, address) = serve(&["typhoon"], Fake::default()).await;
    let mut client = Client::connect(&address).await;
    for (word, message) in [("fail", "out of memory"), ("panic", "crashed")] {
        client.update(json!({"boost": [word]})).await;
        client.append(100, 3200).await;
        let error = client.commit().await;
        assert_eq!(code(&error), "server_error");
        assert!(error["error"]["message"].as_str().unwrap().contains(message));
        client.update(json!({"boost": []})).await;
        client.append(100, 3200).await;
        assert_eq!(client.commit().await["type"], COMPLETED);
    }
}

#[tokio::test]
async fn connections_keep_their_own_audio_and_take_turns() {
    let slow = Duration::from_millis(100);
    let (engine, address) = serve(&["typhoon"], Fake { slow, ..Fake::default() }).await;
    let mut first = Client::connect(&address).await;
    let mut second = Client::connect(&address).await;
    first.append(1, 1600).await;
    second.append(2, 3200).await;
    tokio::join!(first.commit(), second.commit());
    let mut lengths: Vec<_> = engine.calls.lock().unwrap().iter().map(|c| c.1.len()).collect();
    lengths.sort();
    assert_eq!(lengths, [1600, 3200]);
    assert_eq!(engine.overlapped.load(Ordering::SeqCst), 0);
}

#[tokio::test]
async fn health_answers_during_an_utterance() {
    let slow = Duration::from_secs(1);
    let (_, address) = serve(&["typhoon"], Fake { slow, ..Fake::default() }).await;
    let mut client = Client::connect(&address).await;
    client.append(1, 1600).await;
    client.send(json!({"type": "input_audio_buffer.commit"})).await;
    client.receive().await;
    tokio::time::sleep(Duration::from_millis(50)).await;
    let started = Instant::now();
    reqwest::get(format!("http://{address}/health")).await.unwrap();
    assert!(started.elapsed() < Duration::from_millis(500));
    assert_eq!(client.receive().await["type"], COMPLETED);
}

#[tokio::test]
async fn a_two_minute_hold_is_one_utterance() {
    let (engine, address) = serve(&["typhoon"], Fake::default()).await;
    let mut client = Client::connect(&address).await;
    for _ in 0..600 {
        client.append(1, 3200).await;
    }
    client.commit().await;
    assert_eq!(engine.calls.lock().unwrap()[0].1.len(), 1_920_000);
}
