pub fn normalize_domain_name(domain: &str) -> String {
    let mut normalized = domain.trim().trim_end_matches('.').to_ascii_lowercase();
    while normalized.starts_with('.') {
        normalized.remove(0);
    }
    if let Some(rest) = normalized.strip_prefix("www.") {
        normalized = rest.to_string();
    }
    normalized
}

pub fn host_from_url(url: &str) -> Option<String> {
    let rest = url.split_once("://").map(|(_, rest)| rest).unwrap_or(url);
    let host = rest.split(['/', '?', '#']).next().unwrap_or("");
    let host = host.split('@').next_back().unwrap_or(host);
    let host = host.split(':').next().unwrap_or(host);
    let host = normalize_domain_name(host);
    if host.is_empty() {
        None
    } else {
        Some(host)
    }
}

pub fn blocked_domain<'a>(url: &str, disabled_domains: &'a [String]) -> Option<&'a str> {
    let hostname = host_from_url(url)?;
    for blocked in disabled_domains {
        let blocked_name = normalize_domain_name(blocked);
        if blocked_name.is_empty() {
            continue;
        }
        if hostname == blocked_name || hostname.ends_with(&format!(".{blocked_name}")) {
            return Some(blocked.as_str());
        }
    }
    None
}

pub fn validate_http_url(url: &str) -> Result<(), String> {
    let trimmed = url.trim();
    if !(trimmed.starts_with("http://") || trimmed.starts_with("https://")) {
        return Err("URL must start with http:// or https://".into());
    }
    Ok(())
}

/// A clipboard string Python would drop into the URL box: one `http`/`https`
/// link, and not a domain listed in `disabled_domains`.
pub fn clipboard_media_url(text: &str, disabled: &[String]) -> Option<String> {
    let trimmed = text.trim();
    if trimmed.is_empty() || trimmed.chars().any(char::is_whitespace) {
        return None;
    }
    if validate_http_url(trimmed).is_err() || host_from_url(trimmed).is_none() {
        return None;
    }
    if blocked_domain_from_entries(trimmed, disabled).is_some() {
        return None;
    }
    Some(trimmed.to_string())
}

/// `compute_disabled_domains`: normalize each entry, drop empties.
pub fn compute_disabled_domains(domains: &[String]) -> Vec<String> {
    domains
        .iter()
        .map(|domain| normalize_domain_name(domain))
        .filter(|domain| !domain.is_empty())
        .collect()
}

/// `get_blocked_domain(url, DISABLED_DOMAINS)` helper for a raw list of entries.
pub fn blocked_domain_from_entries(url: &str, entries: &[String]) -> Option<String> {
    let normalized = compute_disabled_domains(entries);
    blocked_domain(url, &normalized).map(str::to_string)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn blocks_exact_and_subdomain() {
        let disabled = vec!["youtubes.com".to_string(), "facebooks.com".to_string()];
        assert_eq!(
            blocked_domain("https://www.youtubes.com/watch", &disabled),
            Some("youtubes.com")
        );
        assert_eq!(
            blocked_domain("https://a.facebooks.com/x", &disabled),
            Some("facebooks.com")
        );
        assert!(blocked_domain("https://youtube.com/watch", &disabled).is_none());
    }

    #[test]
    fn rejects_non_http_urls() {
        assert!(validate_http_url("ftp://example.com").is_err());
        assert!(validate_http_url("https://example.com").is_ok());
    }

    #[test]
    fn clipboard_fill_accepts_a_plain_link_and_skips_blocked_domains() {
        let disabled = vec!["youtubes.com".to_string()];
        assert_eq!(
            clipboard_media_url("  https://youtu.be/abc  ", &disabled).as_deref(),
            Some("https://youtu.be/abc")
        );
        assert!(clipboard_media_url("https://www.youtubes.com/watch", &disabled).is_none());
        assert!(clipboard_media_url("not a link", &disabled).is_none());
        assert!(
            clipboard_media_url("https://example.com/a\nhttps://example.com/b", &disabled)
                .is_none()
        );
    }

    #[test]
    fn normalizes_disabled_domains_like_python() {
        let entries = vec![
            "  WWW.YouTubeS.com. ".to_string(),
            "".to_string(),
            ".".to_string(),
        ];
        let computed = compute_disabled_domains(&entries);
        assert_eq!(computed, vec!["youtubes.com".to_string()]);
        assert_eq!(
            blocked_domain_from_entries("https://www.youtubes.com/watch", &entries).as_deref(),
            Some("youtubes.com")
        );
    }
}
