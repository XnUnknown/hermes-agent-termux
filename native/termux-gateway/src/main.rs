use std::env;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::thread;
use std::time::Duration;

use hermes_termux_gateway::{agent_result, allowed_text, reply_chunks};
use serde_json::{Value, json};

const TOKEN_KEY: &str = "HERMES_TERMUX_TELEGRAM_TOKEN";
const OWNER_KEY: &str = "HERMES_TERMUX_TELEGRAM_USER_ID";
const STREAM_LIMIT: u64 = 8 * 1024 * 1024;
const HELP: &str = "hermes-termux-gateway [--check | --version | --help]\n\
Set HERMES_HOME, HERMES_TERMUX_TELEGRAM_TOKEN, and HERMES_TERMUX_TELEGRAM_USER_ID.\n\
HERMES_TERMUX_AGENT optionally selects the Hermes executable (default: hermes).";

type Result<T> = std::result::Result<T, &'static str>;

struct Config {
    token: String,
    owner: i64,
    home: PathBuf,
    agent_bin: std::ffi::OsString,
}

impl Config {
    fn from_env() -> Result<Self> {
        let token = env::var(TOKEN_KEY).map_err(|_| "Telegram bot token is required")?;
        let (id, secret) = token.split_once(':').ok_or("invalid Telegram bot token")?;
        if id.is_empty()
            || !id.bytes().all(|b| b.is_ascii_digit())
            || secret.len() < 20
            || !secret
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-'))
        {
            return Err("invalid Telegram bot token");
        }
        let owner = env::var(OWNER_KEY)
            .ok()
            .and_then(|v| v.parse().ok())
            .filter(|id: &i64| *id > 0)
            .ok_or("a positive Telegram user ID is required")?;
        let home = env::var_os("HERMES_HOME")
            .map(PathBuf::from)
            .filter(|p| p.is_absolute())
            .ok_or("HERMES_HOME must be an absolute path")?;
        Ok(Self {
            token,
            owner,
            home,
            agent_bin: env::var_os("HERMES_TERMUX_AGENT").unwrap_or_else(|| "hermes".into()),
        })
    }
}

pub(crate) fn telegram_client() -> ureq::Agent {
    ureq::Agent::config_builder()
        .timeout_global(Some(Duration::from_secs(40)))
        .max_redirects(0)
        .http_status_as_error(false)
        .proxy(None)
        .build()
        .into()
}

#[derive(Debug, PartialEq, Eq)]
enum RequestError {
    Retry,
    Wait(u64),
    Fatal,
}

fn request(
    client: &ureq::Agent,
    base: &str,
    method: &str,
    data: Value,
) -> std::result::Result<Value, RequestError> {
    let mut response = client
        .post(format!("{base}/{method}"))
        .send_json(&data)
        .map_err(|_| RequestError::Retry)?;
    match response.status().as_u16() {
        401 | 403 | 404 | 409 => return Err(RequestError::Fatal),
        429 => {
            let retry = response
                .body_mut()
                .with_config()
                .limit(8192)
                .read_json::<Value>()
                .ok()
                .and_then(|x| x.pointer("/parameters/retry_after")?.as_u64())
                .unwrap_or(5);
            return Err(RequestError::Wait(retry.clamp(1, 3600)));
        }
        200 => {}
        400..=499 => return Err(RequestError::Fatal),
        _ => return Err(RequestError::Retry),
    }
    let body = response
        .body_mut()
        .with_config()
        .limit(2 * 1024 * 1024)
        .read_json::<Value>()
        .map_err(|_| RequestError::Retry)?;
    if body["ok"].as_bool() == Some(true) {
        Ok(body["result"].clone())
    } else {
        Err(RequestError::Retry)
    }
}

fn agent_reply(config: &Config, text: &str, session: Option<&str>) -> Result<(String, String)> {
    let mut command = Command::new(&config.agent_bin);
    command
        .args([
            "chat",
            "--query-file",
            "-",
            "--format",
            "stream-json",
            "--oneshot",
            "--run-budget",
            "180",
        ])
        .env_remove(TOKEN_KEY)
        .env_remove(OWNER_KEY)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
    if let Some(id) = session {
        command.arg(format!("--resume={id}"));
    }
    let mut child = command.spawn().map_err(|_| "could not launch Hermes")?;
    let result = (|| -> Result<(String, String)> {
        child
            .stdin
            .take()
            .ok_or("Hermes input unavailable")?
            .write_all(text.as_bytes())
            .map_err(|_| "could not send input to Hermes")?;
        let mut bytes = Vec::new();
        child
            .stdout
            .take()
            .ok_or("Hermes output unavailable")?
            .take(STREAM_LIMIT + 1)
            .read_to_end(&mut bytes)
            .map_err(|_| "could not read Hermes output")?;
        if bytes.len() as u64 > STREAM_LIMIT {
            return Err("Hermes output limit exceeded");
        }
        if !child
            .wait()
            .map_err(|_| "could not wait for Hermes")?
            .success()
        {
            return Err("Hermes turn failed");
        }
        agent_result(&bytes)
    })();
    if result.is_err() {
        let _ = child.kill();
        let _ = child.wait();
    }
    result
}

struct Cursor {
    path: PathBuf,
    _lock: File,
    offset: i64,
}

impl Cursor {
    fn open(dir: &Path, bot: &str, owner: i64) -> io::Result<Self> {
        fs::create_dir_all(dir)?;
        let path = dir.join(format!("telegram-{bot}-{owner}.offset"));
        let guard = dir.join(format!("telegram-{bot}.lock"));
        let lock = OpenOptions::new()
            .read(true)
            .write(true)
            .create(true)
            .truncate(false)
            .open(guard)?;
        lock.try_lock()
            .map_err(|_| io::Error::other("bot state is locked"))?;
        let offset = match fs::read_to_string(&path) {
            Ok(text) => text
                .trim()
                .parse::<i64>()
                .ok()
                .filter(|n| *n >= 0)
                .ok_or_else(|| io::Error::other("invalid update cursor"))?,
            Err(e) if e.kind() == io::ErrorKind::NotFound => 0,
            Err(e) => return Err(e),
        };
        Ok(Self {
            path,
            _lock: lock,
            offset,
        })
    }

    fn advance(&mut self, next: i64) -> io::Result<()> {
        let temp = self.path.with_extension("pending");
        let mut file = File::create(&temp)?;
        writeln!(file, "{next}")?;
        file.sync_all()?;
        drop(file);
        fs::rename(temp, &self.path)?;
        self.offset = next;
        Ok(())
    }
}

fn send(client: &ureq::Agent, base: &str, owner: i64, message: &str) -> Result<()> {
    for text in reply_chunks(message) {
        let mut result = request(
            client,
            base,
            "sendMessage",
            json!({"chat_id": owner, "text": text, "link_preview_options": {"is_disabled": true}}),
        );
        if let Err(RequestError::Wait(seconds)) = result {
            thread::sleep(Duration::from_secs(seconds));
            result = request(
                client,
                base,
                "sendMessage",
                json!({"chat_id": owner, "text": text, "link_preview_options": {"is_disabled": true}}),
            );
        }
        result.map_err(|_| "Telegram reply could not be delivered")?;
    }
    Ok(())
}

fn run(config: Config) -> Result<()> {
    let client = telegram_client();
    let base = format!("https://api.telegram.org/bot{}", config.token);
    let bot = config
        .token
        .split_once(':')
        .map(|pair| pair.0)
        .ok_or("invalid Telegram bot token")?;
    let mut cursor = Cursor::open(&config.home.join("termux-gateway"), bot, config.owner)
        .map_err(|_| "could not open gateway state (another copy may be running)")?;
    let mut session = None::<String>;
    let mut delay = 1;
    eprintln!("Termux gateway polling Telegram (private text only)");
    loop {
        let updates = match request(
            &client,
            &base,
            "getUpdates",
            json!({
                "offset": cursor.offset, "timeout": 25, "limit": 20, "allowed_updates": ["message"]
            }),
        ) {
            Ok(value) => {
                delay = 1;
                value
            }
            Err(RequestError::Fatal) => {
                return Err("Telegram refused polling (check token, webhook, or another poller)");
            }
            Err(RequestError::Wait(seconds)) => {
                thread::sleep(Duration::from_secs(seconds));
                continue;
            }
            Err(RequestError::Retry) => {
                eprintln!("Telegram polling unavailable; retrying");
                thread::sleep(Duration::from_secs(delay));
                delay = (delay * 2).min(30);
                continue;
            }
        };
        let updates = updates.as_array().ok_or("invalid Telegram update list")?;
        for update in updates {
            let Some(id) = update["update_id"]
                .as_i64()
                .filter(|&id| id >= cursor.offset)
            else {
                continue;
            };
            let Some(next) = id.checked_add(1) else {
                return Err("invalid Telegram update ID");
            };
            // At most once: a killed agent turn is not replayed automatically, because it may have run tools.
            cursor
                .advance(next)
                .map_err(|_| "could not save Telegram update cursor")?;
            let Some(text) = allowed_text(update, config.owner) else {
                continue;
            };
            let answer = if text.trim() == "/new" {
                session = None;
                "Started a new Hermes session.".into()
            } else {
                match agent_reply(&config, text, session.as_deref()) {
                    Ok((reply, id)) => {
                        session = Some(id);
                        reply
                    }
                    Err(reason) => {
                        eprintln!("{reason}");
                        "Hermes couldn't complete that turn. Check the agent configuration on the device.".into()
                    }
                }
            };
            if let Err(reason) = send(&client, &base, config.owner, &answer) {
                eprintln!("{reason}");
            }
        }
    }
}

fn main() -> std::process::ExitCode {
    match env::args().skip(1).collect::<Vec<_>>().as_slice() {
        [f] if f == "--version" => {
            println!("hermes-termux-gateway {}", env!("CARGO_PKG_VERSION"));
            return std::process::ExitCode::SUCCESS;
        }
        [f] if f == "--help" => {
            println!("{HELP}");
            return std::process::ExitCode::SUCCESS;
        }
        [f] if f == "--check" => match Config::from_env() {
            Ok(_) => {
                println!("Termux gateway settings valid (no network requests made)");
                return std::process::ExitCode::SUCCESS;
            }
            Err(reason) => {
                eprintln!("{reason}");
                return std::process::ExitCode::from(2);
            }
        },
        [] => {}
        _ => {
            eprintln!("{HELP}");
            return std::process::ExitCode::from(2);
        }
    }
    match Config::from_env().and_then(run) {
        Ok(()) => std::process::ExitCode::SUCCESS,
        Err(reason) => {
            eprintln!("{reason}");
            std::process::ExitCode::FAILURE
        }
    }
}
