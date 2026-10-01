//! Windows auto-start (WP1/WP7).
//!
//! Ported from `media_download.py`: `is_auto_start_enabled` / `toggle_auto_start`.
//! Python uses `winreg` against
//! `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` with the value name
//! `Video Downloader`; this uses the same registry key/value through the Win32
//! registry API, so the Python and Rust apps see each other's setting.

/// Registry value name Python writes (kept identical for cross-app parity).
pub const AUTO_START_VALUE_NAME: &str = "Video Downloader";

/// `is_auto_start_enabled`: is the Run entry present?
pub fn is_enabled() -> bool {
    #[cfg(windows)]
    {
        imp::is_enabled()
    }
    #[cfg(not(windows))]
    {
        false
    }
}

/// The command string stored for auto-start (the running executable).
pub fn auto_start_command() -> String {
    std::env::current_exe()
        .map(|path| path.display().to_string())
        .unwrap_or_default()
}

/// `toggle_auto_start`: write or delete the Run entry.
pub fn set_enabled(enabled: bool) -> Result<(), String> {
    #[cfg(windows)]
    {
        imp::set_enabled(enabled, &auto_start_command())
    }
    #[cfg(not(windows))]
    {
        let _ = enabled;
        Err("Auto-start is available on Windows only.".into())
    }
}

#[cfg(windows)]
mod imp {
    use std::ffi::OsStr;
    use std::os::windows::ffi::OsStrExt;

    use windows_sys::Win32::Foundation::ERROR_SUCCESS;
    use windows_sys::Win32::System::Registry::{
        RegCloseKey, RegDeleteValueW, RegOpenKeyExW, RegQueryValueExW, RegSetValueExW, HKEY,
        HKEY_CURRENT_USER, KEY_READ, KEY_SET_VALUE, REG_SZ,
    };

    const RUN_KEY: &str = r"Software\Microsoft\Windows\CurrentVersion\Run";

    fn wide(value: &str) -> Vec<u16> {
        OsStr::new(value)
            .encode_wide()
            .chain(std::iter::once(0))
            .collect()
    }

    pub fn is_enabled() -> bool {
        let subkey = wide(RUN_KEY);
        let name = wide(super::AUTO_START_VALUE_NAME);
        unsafe {
            let mut key: HKEY = std::ptr::null_mut();
            if RegOpenKeyExW(HKEY_CURRENT_USER, subkey.as_ptr(), 0, KEY_READ, &mut key)
                != ERROR_SUCCESS
            {
                return false;
            }
            let mut kind = 0u32;
            let mut size = 0u32;
            let status = RegQueryValueExW(
                key,
                name.as_ptr(),
                std::ptr::null(),
                &mut kind,
                std::ptr::null_mut(),
                &mut size,
            );
            RegCloseKey(key);
            status == ERROR_SUCCESS
        }
    }

    pub fn set_enabled(enabled: bool, command: &str) -> Result<(), String> {
        let subkey = wide(RUN_KEY);
        let name = wide(super::AUTO_START_VALUE_NAME);
        unsafe {
            let mut key: HKEY = std::ptr::null_mut();
            if RegOpenKeyExW(
                HKEY_CURRENT_USER,
                subkey.as_ptr(),
                0,
                KEY_SET_VALUE,
                &mut key,
            ) != ERROR_SUCCESS
            {
                return Err("Could not open the auto-start registry key.".into());
            }

            let status = if enabled {
                let data = wide(command);
                let bytes = std::slice::from_raw_parts(
                    data.as_ptr() as *const u8,
                    data.len() * std::mem::size_of::<u16>(),
                );
                RegSetValueExW(
                    key,
                    name.as_ptr(),
                    0,
                    REG_SZ,
                    bytes.as_ptr(),
                    bytes.len() as u32,
                )
            } else {
                RegDeleteValueW(key, name.as_ptr())
            };
            RegCloseKey(key);

            // Deleting a value that is already absent is not an error in Python.
            if status == ERROR_SUCCESS || !enabled {
                Ok(())
            } else {
                Err(format!(
                    "Auto-start registry update failed (code {status})."
                ))
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn value_name_matches_python() {
        assert_eq!(AUTO_START_VALUE_NAME, "Video Downloader");
    }

    #[test]
    fn command_points_at_this_executable() {
        assert!(!auto_start_command().is_empty());
    }
}
