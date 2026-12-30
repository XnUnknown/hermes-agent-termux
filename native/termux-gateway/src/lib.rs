//! Policy and message handling for the standalone Termux messaging transport.

use serde_json::Value;

pub fn allowed_text(update: &Value, owner: i64) -> Option<&str> {
    let message = update.get("message")?;
    if owner <= 0
        || message.pointer("/chat/type")?.as_str()? != "private"
        || message.pointer("/chat/id")?.as_i64()? != owner
        || message.pointer("/from/id")?.as_i64()? != owner
        || message.pointer("/from/is_bot").and_then(Value::as_bool) == Some(true)
    {
        return None;
    }
    message
        .get("text")?
        .as_str()
        .filter(|text| !text.trim().is_empty())
}

pub fn reply_chunks(text: &str) -> Vec<&str> {
    let mut chunks = Vec::new();
    let (mut start, mut units) = (0, 0);
    for (index, ch) in text.char_indices() {
        if units + ch.len_utf16() > 4096 {
            chunks.push(&text[start..index]);
            start = index;
            units = 0;
        }
        units += ch.len_utf16();
    }
    if start < text.len() {
        chunks.push(&text[start..]);
    }
    chunks
}

pub fn agent_result(output: &[u8]) -> Result<(String, String), &'static str> {
    let event = output
        .split(|&b| b == b'\n')
        .rev()
        .filter_map(|line| serde_json::from_slice::<Value>(line).ok())
        .find(|event| event["type"] == "result")
        .ok_or("agent did not emit a result")?;
    if event["exit_code"].as_i64() != Some(0) {
        return Err("agent returned an error");
    }
    let text = event["text"]
        .as_str()
        .filter(|s| !s.trim().is_empty())
        .ok_or("agent returned no reply")?;
    let session = event["session_id"]
        .as_str()
        .filter(|s| !s.is_empty())
        .ok_or("agent returned no session ID")?;
    Ok((text.to_owned(), session.to_owned()))
}
