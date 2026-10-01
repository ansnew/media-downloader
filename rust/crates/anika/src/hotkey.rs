//! Global hotkey — a port of `anika/app/hotkey.py` (Ctrl+Shift+M toggles
//! visibility by default; the combo comes from config `hotkey`).

use global_hotkey::hotkey::{Code, HotKey, Modifiers};
use global_hotkey::{GlobalHotKeyEvent, GlobalHotKeyManager};

pub struct HotkeyManager {
    _manager: GlobalHotKeyManager,
    id: u32,
}

impl HotkeyManager {
    pub fn install(combo: &str) -> Option<Self> {
        let hotkey = parse_hotkey(combo)?;
        let manager = GlobalHotKeyManager::new().ok()?;
        manager.register(hotkey).ok()?;
        Some(Self {
            _manager: manager,
            id: hotkey.id(),
        })
    }

    /// Non-blocking: returns `true` when our hotkey fired since the last poll.
    pub fn poll(&self) -> bool {
        let mut fired = false;
        while let Ok(event) = GlobalHotKeyEvent::receiver().try_recv() {
            if event.id == self.id {
                fired = true;
            }
        }
        fired
    }
}

fn parse_hotkey(combo: &str) -> Option<HotKey> {
    let mut modifiers = Modifiers::empty();
    let mut code = None;
    for part in combo.split('+') {
        match part.trim().to_ascii_lowercase().as_str() {
            "ctrl" | "control" => modifiers |= Modifiers::CONTROL,
            "shift" => modifiers |= Modifiers::SHIFT,
            "alt" => modifiers |= Modifiers::ALT,
            "win" | "meta" | "super" => modifiers |= Modifiers::SUPER,
            other => code = key_code(other),
        }
    }
    Some(HotKey::new(Some(modifiers), code?))
}

fn key_code(key: &str) -> Option<Code> {
    Some(match key {
        "a" => Code::KeyA,
        "b" => Code::KeyB,
        "c" => Code::KeyC,
        "d" => Code::KeyD,
        "e" => Code::KeyE,
        "f" => Code::KeyF,
        "g" => Code::KeyG,
        "h" => Code::KeyH,
        "i" => Code::KeyI,
        "j" => Code::KeyJ,
        "k" => Code::KeyK,
        "l" => Code::KeyL,
        "m" => Code::KeyM,
        "n" => Code::KeyN,
        "o" => Code::KeyO,
        "p" => Code::KeyP,
        "q" => Code::KeyQ,
        "r" => Code::KeyR,
        "s" => Code::KeyS,
        "t" => Code::KeyT,
        "u" => Code::KeyU,
        "v" => Code::KeyV,
        "w" => Code::KeyW,
        "x" => Code::KeyX,
        "y" => Code::KeyY,
        "z" => Code::KeyZ,
        "0" => Code::Digit0,
        "1" => Code::Digit1,
        "2" => Code::Digit2,
        "3" => Code::Digit3,
        "4" => Code::Digit4,
        "5" => Code::Digit5,
        "6" => Code::Digit6,
        "7" => Code::Digit7,
        "8" => Code::Digit8,
        "9" => Code::Digit9,
        _ => return None,
    })
}
