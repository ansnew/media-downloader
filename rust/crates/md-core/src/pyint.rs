//! `int(str)` — Python 3 integer parsing, including PEP 515 underscore digits.
//!
//! Python's `int("1_000") == 1000` while Rust's `"1_000".parse::<i64>()`
//! fails, so the settings sanitizers must not use `parse` directly. Rules
//! reproduced here (verified against CPython 3.13):
//!
//! - optional `+` / `-` sign,
//! - ASCII digits 0-9 (Python also accepts other Unicode decimal digits such
//!   as fullwidth `１_０` or Arabic-Indic `١٠`; that corner is not worth a
//!   Unicode table here and is recorded as an accepted deviation in
//!   `PARITY.md` — real settings files are ASCII),
//! - single underscores allowed **between** digits only (`1_000` ok;
//!   `_100`, `1__0`, `10_`, `1_000.5` all fail),
//! - surrounding whitespace is already stripped by the callers.
//!
//! Returns `None` where Python raises `ValueError`.

/// `int(text)` for a base-10 Python string; `None` on `ValueError`.
pub fn py_int(text: &str) -> Option<i64> {
    let mut chars = text.chars().peekable();

    let negative = match chars.peek() {
        Some('+') => {
            chars.next();
            false
        }
        Some('-') => {
            chars.next();
            true
        }
        _ => false,
    };

    let mut digits: Vec<u32> = Vec::new();
    let mut previous_was_digit = false;
    while let Some(&ch) = chars.peek() {
        if let Some(value) = ch.to_digit(10) {
            digits.push(value);
            previous_was_digit = true;
            chars.next();
        } else if ch == '_' {
            // An underscore is legal only between two digits.
            if !previous_was_digit {
                return None;
            }
            previous_was_digit = false;
            chars.next();
        } else {
            return None;
        }
    }
    // Trailing underscore (`10_`) or no digits at all.
    if !previous_was_digit || digits.is_empty() {
        return None;
    }

    let mut number: i64 = 0;
    for digit in digits {
        number = number.checked_mul(10)?.checked_add(digit as i64)?;
    }
    Some(if negative { -number } else { number })
}

#[cfg(test)]
mod tests {
    use super::py_int;

    #[test]
    fn matches_python_int() {
        // Plain values.
        assert_eq!(py_int("0"), Some(0));
        assert_eq!(py_int("42"), Some(42));
        assert_eq!(py_int("+7"), Some(7));
        assert_eq!(py_int("-7"), Some(-7));
        // PEP 515 underscore literals: `int("1_000") == 1000`.
        assert_eq!(py_int("1_000"), Some(1000));
        assert_eq!(py_int(" 1_0 ".trim()), Some(10));
        assert_eq!(py_int("1_000_0"), Some(10000));
        assert_eq!(py_int("+1_0"), Some(10));
        assert_eq!(py_int("-1_0"), Some(-10));
        // Unicode decimals: Python parses them, this port does not (accepted
        // deviation, see PARITY.md).
        assert_eq!(py_int("\u{FF11}_\u{FF10}"), None);
        assert_eq!(py_int("\u{0661}\u{0660}"), None);
        // ValueError cases.
        assert_eq!(py_int("1_000.5"), None);
        assert_eq!(py_int("1__0"), None);
        assert_eq!(py_int("_100"), None);
        assert_eq!(py_int("10_"), None);
        assert_eq!(py_int("0x1_0"), None);
        assert_eq!(py_int(""), None);
        assert_eq!(py_int("_"), None);
        assert_eq!(py_int("+"), None);
        assert_eq!(py_int("abc"), None);
        // Overflow: Python ints are unbounded, callers treat failure as the
        // fallback value, so saturate like a parse error would.
        assert_eq!(py_int("99999999999999999999999"), None);
    }

    #[test]
    fn sanitize_max_files_accepts_underscore_literals() {
        // `max(1, int("1_000"))` == "1000".
        assert_eq!(
            crate::settings::sanitize_max_files(&serde_json::json!("1_000")),
            "1000"
        );
        assert_eq!(
            crate::settings::sanitize_max_files(&serde_json::json!("5_0")),
            "50"
        );
        // Malformed underscores still fall back to the default.
        assert_eq!(
            crate::settings::sanitize_max_files(&serde_json::json!("1__0")),
            "100"
        );
        assert_eq!(
            crate::settings::sanitize_max_files(&serde_json::json!("10_")),
            "100"
        );
    }

    #[test]
    fn ytdlp_sanitize_max_files_accepts_underscore_literals() {
        assert_eq!(crate::ytdlp::sanitize_max_files("1_000"), "1000");
        assert_eq!(crate::ytdlp::sanitize_max_files("2_5"), "25");
        assert_eq!(crate::ytdlp::sanitize_max_files("1__0"), "100");
    }
}
