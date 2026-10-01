pub mod anika;
pub mod autostart;
pub mod bg;
pub mod capture;
pub mod converter;
pub mod direct;
pub mod ffmpeg;
pub mod flags;
pub mod logging;
pub mod paths;
pub mod preview;
pub mod pyint;
pub mod recorder;
pub mod settings;
pub mod update;
pub mod url_policy;
pub mod ytdlp;

pub use anika::{load_config, load_tasks, request_focus, running_pid};
pub use flags::AppFlags;
pub use logging::Logger;
pub use paths::{ensure_user_data_dir, project_root, user_data_dir};
pub use pyint::py_int;
pub use settings::AppSettings;

/// `APP_VERSION_MAIN` / `CURRENT_VERSION` in the Python app.
pub const APP_VERSION: &str = "3.0.0";
