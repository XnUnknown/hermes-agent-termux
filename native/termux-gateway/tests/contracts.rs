use hermes_termux_gateway::{agent_result, allowed_text, reply_chunks};
use serde_json::json;

fn message() -> serde_json::Value {
    json!({"message":{"from":{"id":42},"chat":{"id":42,"type":"private"},"text":"hello"}})
}

#[test]
fn permits_only_the_configured_users_private_text() {
    let mut update = message();
    assert_eq!(allowed_text(&update, 42), Some("hello"));
    assert_eq!(allowed_text(&update, 7), None);
    update["message"]["chat"]["type"] = json!("group");
    assert_eq!(allowed_text(&update, 42), None);
    update = message();
    update["message"]["chat"]["id"] = json!(99);
    assert_eq!(allowed_text(&update, 42), None);
    update = message();
    update["message"]["from"]["is_bot"] = json!(true);
    assert_eq!(allowed_text(&update, 42), None);
    assert_eq!(
        allowed_text(&json!({"edited_message":message()["message"]}), 42),
        None
    );
}

#[test]
fn chunks_respect_telegram_limits_without_splitting_unicode() {
    let text = "🎵".repeat(4096);
    let chunks = reply_chunks(&text);
    assert!(chunks.len() > 1);
    assert!(chunks.iter().all(|x| x.encode_utf16().count() <= 4096));
    assert_eq!(chunks.concat(), text);
}

#[test]
fn accepts_only_a_successful_final_cli_result() {
    assert_eq!(agent_result(b"log\n{\"type\":\"result\",\"text\":\"answer\",\"session_id\":\"s1\",\"exit_code\":0}\n").unwrap(), ("answer".into(), "s1".into()));
    assert!(agent_result(b"{\"type\":\"result\",\"result\":\"failure\",\"session_id\":\"s1\",\"is_error\":true}\n").is_err());
    assert!(agent_result(b"{\"type\":\"assistant\",\"result\":\"partial\"}\n").is_err());
}
