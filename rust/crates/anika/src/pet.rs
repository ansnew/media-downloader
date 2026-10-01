//! The Anika pet window — a port of `anika/app/pet.py`.
//!
//! The window is transparent, undecorated and always-on-top. Because egui has
//! no global click-through or per-pixel window shaping, the sprite is drawn onto
//! a transparent panel and drag/click is handled by the whole panel (see the
//! deviation notes in the final report).

use std::time::{Duration, Instant};

use eframe::egui;
use egui::{Color32, FontId, Pos2, Rect, Vec2};
use md_core::anika::{self, BreakEvent, LocalDateTime, Task, TimerEvent, UserTimer};
use serde_json::{json, Map, Value};

use crate::assets::{AssetManager, BASE_SPRITE_HEIGHT};
use crate::config;
use crate::edge_hide::{self, EdgeHide};
use crate::hotkey::HotkeyManager;
use crate::menu_actions;
use crate::particles::ParticleSystem;
use crate::rng::Rng;
use crate::theme;
use crate::tray::AnikaTray;
use crate::window_detector::WindowDetector;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum PetState {
    Idle,
    Action,
    Sleeping,
    Dance,
    Study,
    Tea,
    Broom,
    Blush,
    Laugh,
    Shocked,
    Waving,
    Crying,
    Eating,
    Peek,
    Focus,
    Chase,
    Hide,
    Happy,
    Drag,
    DragHidden,
    EdgeReturn,
}

impl PetState {
    /// Menu action keys map 1:1 onto states (except the tool actions).
    fn from_action(action: &str) -> Option<PetState> {
        Some(match action {
            "action" => PetState::Action,
            "sleeping" => PetState::Sleeping,
            "dance" => PetState::Dance,
            "waving" => PetState::Waving,
            "crying" => PetState::Crying,
            "eating" => PetState::Eating,
            "study" => PetState::Study,
            "tea" => PetState::Tea,
            "broom" => PetState::Broom,
            "blush" => PetState::Blush,
            "laugh" => PetState::Laugh,
            "shocked" => PetState::Shocked,
            "peek" => PetState::Peek,
            "focus" => PetState::Focus,
            "chase" => PetState::Chase,
            "hide" => PetState::Hide,
            _ => return None,
        })
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Panel {
    Pet,
    Today,
    Workday,
    Settings,
}

struct Speech {
    text: String,
    color: Color32,
    until: Instant,
}

/// The assistant window state.
pub struct AnikaApp {
    config: Map<String, Value>,
    tasks: Vec<Task>,
    session: anika::SessionMemory,
    timer: UserTimer,
    breaks: anika::BreakScheduler,
    particles: ParticleSystem,
    assets: AssetManager,
    detector: WindowDetector,
    rng: Rng,
    _tray: Option<AnikaTray>,
    hotkeys: Option<HotkeyManager>,

    state: PetState,
    panel: Panel,
    pos: Pos2,
    size: Vec2,
    facing_left: bool,
    squash_x: f32,
    squash_y: f32,
    happy_time: f32,
    hide_timer: f32,
    chase_timer: f32,
    peek_edge: &'static str,
    peek_phase: &'static str,
    peek_timer: f32,
    peek_target_x: f32,
    peek_exit_x: f32,
    peek_entered: bool,
    anim_time: f32,
    vx: f32,
    vy: f32,
    is_dragging: bool,
    drag_init: Pos2,
    drag_cursor_offscreen: bool,
    drag_exit_side: Option<&'static str>,
    edge_hide_side: Option<&'static str>,
    edge_return_phase: Option<&'static str>,
    edge_return_timer: f32,
    edge_sneak_target: f32,
    edge_jump: f32,
    hidden_until: Option<Instant>,
    visible: bool,
    on_window_perch: bool,
    is_anchored: bool,

    speech: Option<Speech>,
    new_task_text: String,
    new_task_slot: String,
    new_task_clock: String,
    new_task_meridian: String,
    custom_timer_mins: i64,

    last_update: Instant,
    next_state_tick: Instant,
    last_task_check: Instant,
    last_clock_check: Instant,
    last_session_check: Instant,
    last_break_poll: Instant,
    last_timer_tick: Instant,
    last_activity: Instant,
    last_clock_hour: u32,
    session_reminded_milestone: i64,
    session_start: Instant,
    fairy_dust_timer: i32,
    break_signature: (i64, i64),
    quit_requested: bool,
}

impl AnikaApp {
    pub fn new(cc: &eframe::CreationContext<'_>) -> Self {
        theme::install_fonts(&cc.egui_ctx);
        let _ = std::fs::create_dir_all(md_core::paths::anika_dir());
        let _ = anika::write_pid(std::process::id());

        let config = anika::load_config();
        let breaks = anika::BreakScheduler::new(
            anika::config_i64(&config, "break_interval_mins", 30),
            anika::config_i64(&config, "break_stay_secs", 10),
        );
        let now = config::local_now();
        let hotkey = anika::config_str(&config, "hotkey", "ctrl+shift+m");
        let custom_timer_mins = anika::clamp_custom_timer_mins(anika::config_f64(
            &config,
            "last_custom_timer_mins",
            20.0,
        ));
        let mut app = Self {
            config,
            tasks: anika::load_tasks(),
            session: anika::SessionMemory::load(),
            timer: UserTimer::new(),
            breaks,
            particles: ParticleSystem::new(),
            assets: AssetManager::new(),
            detector: WindowDetector::new(),
            rng: Rng::from_entropy(),
            _tray: AnikaTray::install(),
            hotkeys: HotkeyManager::install(&hotkey),
            state: PetState::Idle,
            panel: Panel::Pet,
            pos: Pos2::new(1200.0, 600.0),
            size: Vec2::new(360.0, 380.0),
            facing_left: true,
            squash_x: 1.0,
            squash_y: 1.0,
            happy_time: 0.0,
            hide_timer: 0.0,
            chase_timer: 0.0,
            peek_edge: "left",
            peek_phase: "slide_in",
            peek_timer: 0.0,
            peek_target_x: 0.0,
            peek_exit_x: 0.0,
            peek_entered: false,
            anim_time: 0.0,
            vx: 0.0,
            vy: 0.0,
            is_dragging: false,
            drag_init: Pos2::ZERO,
            drag_cursor_offscreen: false,
            drag_exit_side: None,
            edge_hide_side: None,
            edge_return_phase: None,
            edge_return_timer: 0.0,
            edge_sneak_target: 0.0,
            edge_jump: 0.0,
            hidden_until: None,
            visible: true,
            on_window_perch: false,
            is_anchored: false,
            speech: None,
            new_task_text: String::new(),
            new_task_slot: anika::default_task_slot(now).to_string(),
            new_task_clock: String::new(),
            new_task_meridian: anika::default_meridian(now, anika::default_task_slot(now))
                .to_string(),
            custom_timer_mins,
            last_update: Instant::now(),
            next_state_tick: Instant::now() + Duration::from_secs(3),
            last_task_check: Instant::now(),
            last_clock_check: Instant::now(),
            last_session_check: Instant::now(),
            last_break_poll: Instant::now(),
            last_timer_tick: Instant::now(),
            last_activity: Instant::now(),
            last_clock_hour: now.hour,
            session_reminded_milestone: 0,
            session_start: Instant::now(),
            fairy_dust_timer: 0,
            break_signature: (0, 0),
            quit_requested: false,
        };
        app.break_signature = app.break_settings_tuple();
        // The old factory value was "mix", which drew Bengali before a Bangla
        // font was installed. English is the default; Bengali and Mixed stay
        // available in Settings and are left alone once this flag is saved.
        if !app.config.contains_key("language_explicit") {
            if app.cfg_str("language", "en") == "mix" {
                app.config.insert("language".into(), json!("en"));
            }
            app.config.insert("language_explicit".into(), json!(true));
            let _ = anika::save_config(&app.config);
        }
        app.update_dimensions();
        app.greet();
        app
    }

    // ── Config helpers ───────────────────────────────────────────────────

    fn cfg_str(&self, key: &str, default: &str) -> String {
        anika::config_str(&self.config, key, default)
    }

    fn cfg_bool(&self, key: &str, default: bool) -> bool {
        anika::config_bool(&self.config, key, default)
    }

    fn cfg_i64(&self, key: &str, default: i64) -> i64 {
        anika::config_i64(&self.config, key, default)
    }

    fn cfg_f64(&self, key: &str, default: f64) -> f64 {
        anika::config_f64(&self.config, key, default)
    }

    fn set_config(&mut self, key: &str, value: Value) {
        self.config.insert(key.to_string(), value);
        let _ = anika::save_config(&self.config);
    }

    fn save(&self) {
        let _ = anika::save_config(&self.config);
        let _ = anika::save_tasks(&self.tasks);
        let _ = self.session.save();
    }

    fn scale(&self) -> f32 {
        self.cfg_f64("scale", 1.4).clamp(0.5, 2.5) as f32
    }

    fn language(&self) -> String {
        self.cfg_str("language", "en")
    }

    // ── Speech ───────────────────────────────────────────────────────────

    fn speech_bubble(&mut self, category: &str) -> String {
        let lines = anika::speech_lines(category);
        if lines.is_empty() {
            return String::new();
        }
        let (bn, en) = *self.rng.choice(lines);
        match self.language().as_str() {
            "bn" => bn.to_string(),
            "en" => en.to_string(),
            _ => {
                if self.rng.f64() > 0.4 {
                    bn.to_string()
                } else {
                    format!("{bn}\n({en})")
                }
            }
        }
    }

    fn show_speech(&mut self, text: impl Into<String>, color: Color32, duration: Duration) {
        self.speech = Some(Speech {
            text: text.into(),
            color,
            until: Instant::now() + duration,
        });
    }

    fn greet(&mut self) {
        let now = config::local_now();
        let category = anika::time_aware_speech_category(now.hour);
        let text = self.speech_bubble(category);
        self.show_speech(
            text,
            Color32::from_rgb(0xa7, 0x8b, 0xfa),
            Duration::from_secs(3),
        );
    }

    // ── Dimensions / geometry ────────────────────────────────────────────

    fn update_dimensions(&mut self) {
        let scale = self.scale();
        let base_width = BASE_SPRITE_HEIGHT + 140.0;
        let base_height = BASE_SPRITE_HEIGHT + 160.0;
        let char_h = BASE_SPRITE_HEIGHT * scale;
        let pad_side = 70.0 * scale;
        let pad_top = 100.0 * scale;
        let pad_bottom = 28.0 * scale;
        let width = (base_width * scale).max(char_h + pad_side * 2.0);
        let height = (base_height * scale).max(char_h + pad_top + pad_bottom);
        self.size = Vec2::new(width, height);
    }

    fn monitor(&self, ctx: &egui::Context) -> Vec2 {
        ctx.input(|input| input.viewport().monitor_size)
            .unwrap_or(Vec2::new(1920.0, 1080.0))
    }

    /// `(min_x, min_y, max_x, max_y)` for the window's top-left corner.
    fn bounds(&self, ctx: &egui::Context) -> (f32, f32, f32, f32) {
        let monitor = self.monitor(ctx);
        (0.0, 0.0, monitor.x - self.size.x, monitor.y - self.size.y)
    }

    fn idle_seconds(&self, now: Instant) -> f64 {
        now.duration_since(self.last_activity).as_secs_f64()
    }

    // ── State machine ────────────────────────────────────────────────────

    fn set_state(&mut self, state: PetState) {
        self.state = state;
        self.anim_time = 0.0;
        let (w, h) = (self.size.x, self.size.y);
        match state {
            PetState::Idle | PetState::Happy => {
                self.vx = 0.0;
                self.vy = 0.0;
            }
            PetState::Action => {
                self.vx = 0.0;
                self.vy = 0.0;
                self.particles
                    .add_sparks(&mut self.rng, w / 2.0, h / 2.0 + 10.0, 20);
                self.particles.add_magic_circle_sparkles(
                    &mut self.rng,
                    w / 2.0,
                    h - 30.0,
                    40.0,
                    10,
                );
                let text = self.speech_bubble("cast_spell");
                self.show_speech(
                    text,
                    Color32::from_rgb(0xa7, 0x8b, 0xfa),
                    Duration::from_millis(2500),
                );
            }
            PetState::Sleeping => {
                self.vx = 0.0;
                self.vy = 0.0;
                let text = self.speech_bubble("sleep");
                self.show_speech(
                    text,
                    Color32::from_rgb(0xc4, 0xb5, 0xfd),
                    Duration::from_secs(3),
                );
            }
            PetState::Dance => {
                self.vx = 0.0;
                self.vy = 0.0;
                self.particles
                    .add_sparks(&mut self.rng, w / 2.0, h / 2.0 + 10.0, 12);
                self.particles
                    .add_rainbow_ribbon(&mut self.rng, w / 2.0, h / 2.0, 6);
                self.show_speech(
                    "💃 হিহি, আমি একটু নেচে নিই!\n(Let me dance a bit!)",
                    Color32::from_rgb(0xf0, 0xab, 0xfc),
                    Duration::from_secs(3),
                );
            }
            PetState::Blush => {
                self.vx = 0.0;
                self.vy = 0.0;
                self.particles
                    .add_hearts(&mut self.rng, w / 2.0, h / 2.0 + 10.0, 7);
                let text = self.speech_bubble("click");
                self.show_speech(
                    text,
                    Color32::from_rgb(0xfd, 0xa4, 0xaf),
                    Duration::from_millis(2500),
                );
            }
            PetState::Waving => {
                self.vx = 0.0;
                self.vy = 0.0;
                self.particles
                    .add_hearts(&mut self.rng, w / 2.0, h / 2.0 + 10.0, 5);
                let text = self.speech_bubble("waving");
                self.show_speech(
                    text,
                    Color32::from_rgb(0xbb, 0xf7, 0xd0),
                    Duration::from_secs(3),
                );
            }
            PetState::Shocked => {
                self.vx = 0.0;
                self.vy = 0.0;
                let text = self.speech_bubble("shocked");
                self.show_speech(
                    text,
                    Color32::from_rgb(0xfc, 0xa5, 0xa5),
                    Duration::from_millis(2500),
                );
            }
            PetState::Crying => {
                self.vx = 0.0;
                self.vy = 0.0;
                let text = self.speech_bubble("crying");
                self.show_speech(
                    text,
                    Color32::from_rgb(0x93, 0xc5, 0xfd),
                    Duration::from_millis(4000),
                );
            }
            PetState::Eating => {
                self.vx = 0.0;
                self.vy = 0.0;
                self.particles
                    .add_sparks(&mut self.rng, w / 2.0, h / 2.0, 5);
                let text = self.speech_bubble("eating");
                self.show_speech(
                    text,
                    Color32::from_rgb(0xfd, 0xe6, 0x8a),
                    Duration::from_millis(4000),
                );
            }
            PetState::Focus => {
                self.vx = 0.0;
                self.vy = 0.0;
                self.particles
                    .add_hearts(&mut self.rng, w / 2.0, h / 2.0, 12);
                self.show_speech(
                    "🔍 আমি তোমাকে দেখছি!\n(I am looking at you!)",
                    Color32::from_rgb(0x67, 0xe8, 0xf9),
                    Duration::from_millis(4000),
                );
            }
            PetState::Laugh => {
                self.vx = 0.0;
                self.vy = 0.0;
                self.particles
                    .add_sparks(&mut self.rng, w / 2.0, h / 2.0 + 10.0, 10);
                self.show_speech(
                    "😂 হিহিহি! খুব মজা পেলাম!\n(Heehee! That was so funny!)",
                    Color32::from_rgb(0xfd, 0xe6, 0x8a),
                    Duration::from_millis(2500),
                );
            }
            PetState::Tea => {
                self.vx = 0.0;
                self.vy = 0.0;
                self.show_speech(
                    "🍵 একটু চা খাই! মাটির কাপে গরম চা...\n(Ah, sipping hot tea in a clay cup!)",
                    Color32::from_rgb(0xfd, 0xe6, 0x8a),
                    Duration::from_millis(3500),
                );
            }
            PetState::Study => {
                self.vx = 0.0;
                self.vy = 0.0;
                self.show_speech(
                    "📖 মন্ত্রগুলো একটু ঝালিয়ে নিই...\n(Reviewing my magic spells...)",
                    Color32::from_rgb(0x93, 0xc5, 0xfd),
                    Duration::from_millis(3500),
                );
            }
            PetState::Chase => {
                self.chase_timer = 0.0;
                self.show_speech(
                    "🏃‍♀️ ধরবো তোমাকে!\n(I'm gonna catch you!)",
                    Color32::from_rgb(0xfb, 0x92, 0x3c),
                    Duration::from_secs(3),
                );
            }
            PetState::Broom => {
                self.vy = 0.0;
                self.vx = if self.facing_left { -4.5 } else { 4.5 };
                self.show_speech(
                    "🧹 জুম জুম! আমার ঝাড়ু কিন্তু খুব ফাস্ট!\n(Zoom zoom! My broom is super fast!)",
                    Color32::from_rgb(0xbb, 0xf7, 0xd0),
                    Duration::from_secs(3),
                );
            }
            PetState::Hide => {
                self.vx = 0.0;
                self.vy = 0.0;
                self.speech = None;
                self.hide_timer = 0.0;
            }
            PetState::Peek => {
                self.vx = 0.0;
                self.vy = 0.0;
                self.speech = None;
                self.peek_entered = false;
                self.peek_phase = "slide_in";
                self.peek_timer = 0.0;
            }
            PetState::DragHidden | PetState::EdgeReturn | PetState::Drag => {}
        }
    }

    /// Temporary states return to idle after their Python `after(...)` duration.
    fn temporary_state_done(&self) -> bool {
        let seconds = match self.state {
            PetState::Action | PetState::Blush | PetState::Laugh | PetState::Shocked => 2.5,
            PetState::Dance => 4.5,
            PetState::Study | PetState::Tea => 6.0,
            PetState::Broom => 8.0,
            PetState::Waving => 3.5,
            PetState::Crying | PetState::Eating => 4.5,
            PetState::Focus | PetState::Happy => 4.0,
            _ => return false,
        };
        self.anim_time > seconds
    }

    fn state_machine_tick(&mut self, now: Instant) {
        let idle = self.idle_seconds(now);
        let personality = anika::personality_preset(&self.cfg_str("personality", "playful"));
        let (w, h) = (self.size.x, self.size.y);

        if idle > 40.0 {
            if !matches!(
                self.state,
                PetState::Sleeping | PetState::Study | PetState::Drag
            ) {
                self.speech = None;
                if idle > 120.0 || self.rng.chance(0.5) {
                    self.set_state(PetState::Sleeping);
                } else {
                    self.set_state(PetState::Study);
                }
            }
        } else {
            if self.state == PetState::Sleeping {
                self.set_state(PetState::Idle);
                self.happy_time = 2.0;
                self.particles
                    .add_hearts(&mut self.rng, w / 2.0, h / 2.0, 5);
                self.show_speech(
                    "👋 তুমি ফিরে এসেছো! চলো খেলি!\n(You are back! Let's play!)",
                    Color32::from_rgb(0xa7, 0x8b, 0xfa),
                    Duration::from_millis(3500),
                );
            } else if self.state == PetState::Study && self.rng.chance(0.3) {
                self.set_state(PetState::Idle);
            }

            if !matches!(
                self.state,
                PetState::Drag
                    | PetState::Action
                    | PetState::Sleeping
                    | PetState::DragHidden
                    | PetState::EdgeReturn
            ) && !self.is_dragging
            {
                let roll = self.rng.f64();
                if self.is_anchored {
                    if matches!(
                        self.state,
                        PetState::Dance
                            | PetState::Broom
                            | PetState::Chase
                            | PetState::Hide
                            | PetState::Peek
                    ) {
                        self.set_state(PetState::Idle);
                    } else if roll < 0.2 {
                        self.set_state(PetState::Study);
                    } else if roll < 0.4 {
                        self.set_state(PetState::Tea);
                    } else if roll < 0.6 {
                        self.set_state(PetState::Focus);
                    } else if roll < 0.8 {
                        self.set_state(PetState::Eating);
                    } else {
                        self.set_state(PetState::Idle);
                    }
                } else if self.state == PetState::Idle {
                    if roll < 0.28 {
                        self.set_state(PetState::Action);
                    } else if roll < 0.28 + personality.dance_prob {
                        self.set_state(PetState::Dance);
                    } else if roll < 0.40 {
                        self.set_state(PetState::Study);
                    } else if roll < 0.45 {
                        self.set_state(PetState::Tea);
                    } else if roll < 0.50 {
                        self.set_state(PetState::Broom);
                    } else if roll < 0.56 {
                        self.set_state(PetState::Blush);
                    } else if roll < 0.62 {
                        self.set_state(PetState::Laugh);
                    } else if roll < 0.65 {
                        self.set_state(PetState::Peek);
                    } else if roll < 0.68 {
                        self.set_state(PetState::Focus);
                    } else if roll < 0.71 {
                        self.set_state(PetState::Waving);
                    } else if roll < 0.75 {
                        self.set_state(PetState::Chase);
                    } else if roll < 0.78 {
                        self.set_state(PetState::Hide);
                    } else if roll < 0.81 {
                        self.set_state(PetState::Eating);
                    } else if roll < 0.84 {
                        self.set_state(PetState::Crying);
                    }
                } else if matches!(
                    self.state,
                    PetState::Dance
                        | PetState::Study
                        | PetState::Tea
                        | PetState::Broom
                        | PetState::Blush
                        | PetState::Laugh
                        | PetState::Shocked
                        | PetState::Peek
                        | PetState::Focus
                        | PetState::Chase
                        | PetState::Hide
                        | PetState::Waving
                        | PetState::Eating
                        | PetState::Crying
                ) && roll < 0.35
                {
                    self.set_state(PetState::Idle);
                }

                let rate = self.cfg_f64("speech_rate", 0.5) * 0.4 * personality.speech_rate_mult;
                if self.rng.chance(rate) {
                    let text = self.speech_bubble("idle");
                    self.show_speech(
                        text,
                        Color32::from_rgb(0x33, 0x33, 0x33),
                        Duration::from_millis(3500),
                    );
                }
            }
        }
    }

    // ── Update loop ──────────────────────────────────────────────────────

    fn update_loop(&mut self, ctx: &egui::Context, dt: f32) {
        self.squash_x += (1.0 - self.squash_x) * 0.15;
        self.squash_y += (1.0 - self.squash_y) * 0.15;
        if self.happy_time > 0.0 {
            self.happy_time -= dt;
        }
        self.anim_time += dt;

        if self.temporary_state_done() {
            self.set_state(PetState::Idle);
        }

        self.detector.poll();
        let (min_x, min_y, max_x, max_y) = self.bounds(ctx);

        if !self.is_dragging {
            if self.cfg_bool("gravity_enabled", true) && self.state != PetState::Sleeping {
                let pet_cx = (self.pos.x + self.size.x / 2.0) as i32;
                let pet_bottom = (self.pos.y + self.size.y) as i32;
                let floor_y = (min_y + self.size.y) as i32;
                let land_y = self.detector.find_landing_surface(
                    pet_cx,
                    pet_bottom,
                    self.size.x as i32,
                    floor_y,
                );
                let effective_floor = if land_y < floor_y {
                    land_y as f32 - self.size.y
                } else {
                    min_y
                };
                if self.pos.y < effective_floor {
                    self.vy += 0.8;
                    self.pos.y += self.vy;
                    if self.vy > 1.0 {
                        self.squash_y = 1.15;
                        self.squash_x = 0.85;
                    }
                    if self.pos.y >= effective_floor {
                        self.pos.y = effective_floor;
                        let landed_on_window = land_y < floor_y;
                        if self.vy > 3.0 {
                            self.vy = -self.vy * 0.35;
                            self.squash_y = 0.65;
                            self.squash_x = 1.3;
                            self.particles.add_sparks(
                                &mut self.rng,
                                self.size.x / 2.0,
                                self.size.y - 20.0,
                                5,
                            );
                            if landed_on_window {
                                self.on_window_perch = true;
                                self.set_state(PetState::Blush);
                            } else {
                                self.set_state(PetState::Shocked);
                            }
                        } else {
                            self.vy = 0.0;
                            self.on_window_perch = landed_on_window;
                        }
                    }
                } else {
                    self.pos.y = effective_floor;
                    self.vy = 0.0;
                    self.on_window_perch = land_y < floor_y;
                }
            } else {
                self.vy *= 0.95;
                self.on_window_perch = false;
            }

            match self.state {
                PetState::Chase => {
                    if let Some(pointer) = ctx.input(|input| input.pointer.hover_pos()) {
                        let cx = self.pos.x + self.size.x / 2.0;
                        let cy = self.pos.y + self.size.y / 2.0;
                        let (dx, dy) = (pointer.x - cx, pointer.y - cy);
                        let dist = (dx * dx + dy * dy).sqrt();
                        self.chase_timer += dt;
                        if dist > 20.0 {
                            let speed = 1.5 * 2.5;
                            self.vx = dx / dist * speed;
                            self.vy = dy / dist * speed;
                            self.pos.x += self.vx;
                            self.pos.y += self.vy;
                            self.facing_left = dx < 0.0;
                            if self.cfg_bool("magic_trail_enabled", true) && self.rng.chance(0.4) {
                                self.particles.add_magic_trail(
                                    &mut self.rng,
                                    self.size.x / 2.0,
                                    self.size.y - 30.0,
                                );
                            }
                        } else {
                            self.vx = 0.0;
                            self.vy = 0.0;
                            if self.rng.chance(0.05) {
                                self.particles.add_hearts(
                                    &mut self.rng,
                                    self.size.x / 2.0,
                                    self.size.y / 2.0,
                                    2,
                                );
                            }
                        }
                    }
                    if self.chase_timer > 10.0 {
                        self.set_state(PetState::Idle);
                    }
                }
                PetState::Hide => {
                    if self.hide_timer == 0.0 {
                        // Mirrors `set_state("hide")`: tuck into a random screen edge.
                        let edge = *self.rng.choice(&["left", "right", "top"]);
                        match edge {
                            "left" => {
                                self.pos.x = min_x - self.size.x + 40.0;
                                self.pos.y = self.rng.uniform(min_y as f64, max_y as f64) as f32;
                                self.facing_left = false;
                            }
                            "right" => {
                                self.pos.x = max_x + self.size.x - 40.0;
                                self.pos.y = self.rng.uniform(min_y as f64, max_y as f64) as f32;
                                self.facing_left = true;
                            }
                            _ => {
                                self.pos.x = self.rng.uniform(min_x as f64, max_x as f64) as f32;
                                self.pos.y = min_y - self.size.y + 60.0;
                            }
                        }
                    }
                    self.hide_timer += dt;
                    if self.rng.chance(0.005) {
                        self.particles.add_sparks(
                            &mut self.rng,
                            self.size.x / 2.0,
                            self.size.y / 2.0,
                            3,
                        );
                    }
                    if self.hide_timer > 15.0 {
                        self.pos.x = (min_x + max_x) / 2.0;
                        self.pos.y = max_y;
                        self.particles.add_fireworks_burst(
                            &mut self.rng,
                            self.size.x / 2.0,
                            self.size.y / 2.0,
                            25,
                        );
                        self.set_state(PetState::Happy);
                        self.show_speech(
                            "🎉 ইয়েহ! আমি জিতেছি! তুমি খুঁজে পাওনি!\n(Yay! I win! You couldn't find me!)",
                            Color32::from_rgb(0xfd, 0xe6, 0x8a),
                            Duration::from_secs(4),
                        );
                    }
                }
                PetState::Broom => {
                    self.pos.x += self.vx;
                    if self.pos.x <= min_x {
                        self.pos.x = min_x;
                        self.vx = 4.5;
                        self.facing_left = false;
                    } else if self.pos.x >= max_x {
                        self.pos.x = max_x;
                        self.vx = -4.5;
                        self.facing_left = true;
                    }
                    if self.cfg_bool("magic_trail_enabled", true) && self.rng.chance(0.4) {
                        self.particles.add_magic_trail(
                            &mut self.rng,
                            self.size.x / 2.0,
                            self.size.y - 30.0,
                        );
                    }
                }
                PetState::Peek => {
                    if !self.peek_entered {
                        // Mirrors `set_state("peek")`: tuck into a random side edge.
                        self.peek_edge = if self.rng.chance(0.5) {
                            "left"
                        } else {
                            "right"
                        };
                        self.peek_phase = "slide_in";
                        self.peek_timer = 0.0;
                        if self.peek_edge == "left" {
                            self.pos.x = min_x - self.size.x + 10.0;
                            self.peek_target_x = min_x - self.size.x + 140.0;
                            self.peek_exit_x = min_x + 20.0;
                            self.facing_left = false;
                        } else {
                            self.pos.x = max_x + self.size.x - 10.0;
                            self.peek_target_x = max_x + self.size.x - 140.0;
                            self.peek_exit_x = max_x - 20.0;
                            self.facing_left = true;
                        }
                        self.pos.y = max_y;
                        self.peek_entered = true;
                    }
                    match self.peek_phase {
                        "slide_in" => {
                            let dx = self.peek_target_x - self.pos.x;
                            if dx.abs() > 2.0 {
                                self.pos.x += if dx > 0.0 { 3.0 } else { -3.0 };
                            } else {
                                self.pos.x = self.peek_target_x;
                                self.peek_phase = "stay";
                                self.peek_timer = 0.0;
                                self.particles.add_sparks(
                                    &mut self.rng,
                                    self.size.x / 2.0,
                                    self.size.y / 2.0,
                                    5,
                                );
                                self.show_speech(
                                    "👀 উঁকি মারছি! কী করছো তুমি?\n(Peeking! What are you doing?)",
                                    Color32::from_rgb(0xa5, 0xf3, 0xfc),
                                    Duration::from_secs(3),
                                );
                            }
                        }
                        "stay" => {
                            self.peek_timer += dt;
                            if self.peek_timer > 3.5 {
                                if self.rng.chance(0.5) {
                                    self.peek_phase = "slide_out";
                                } else {
                                    self.peek_phase = "walk_out";
                                    self.speech = None;
                                    self.show_speech(
                                        "🚶 আমি বাইরে আসছি!\n(I'm coming out!)",
                                        Color32::from_rgb(0x33, 0x33, 0x33),
                                        Duration::from_secs(2),
                                    );
                                }
                            }
                        }
                        "slide_out" => {
                            let target_hidden = if self.peek_edge == "left" {
                                min_x - self.size.x + 10.0
                            } else {
                                max_x + self.size.x - 10.0
                            };
                            let dx = target_hidden - self.pos.x;
                            if dx.abs() > 2.0 {
                                self.pos.x += if dx > 0.0 { 3.0 } else { -3.0 };
                            } else {
                                self.pos.x = target_hidden;
                                self.set_state(PetState::Idle);
                                self.pos.x = (min_x + max_x) / 2.0;
                                self.pos.y = max_y;
                                self.particles.add_sparks(
                                    &mut self.rng,
                                    self.size.x / 2.0,
                                    self.size.y / 2.0,
                                    8,
                                );
                                self.show_speech(
                                    "🔮 তা-দা! আমি আবার চলে এসেছি!\n(Ta-da! I'm back!)",
                                    Color32::from_rgb(0xc0, 0x84, 0xfc),
                                    Duration::from_millis(2500),
                                );
                            }
                        }
                        "walk_out" => {
                            let dx = self.peek_exit_x - self.pos.x;
                            if dx.abs() > 3.0 {
                                self.facing_left = dx < 0.0;
                                self.pos.x += if dx > 0.0 { 4.0 } else { -4.0 };
                            } else {
                                self.pos.x = self.peek_exit_x;
                                self.set_state(PetState::Idle);
                            }
                        }
                        _ => {}
                    }
                }
                PetState::EdgeReturn => self.update_edge_return(),
                _ => {
                    self.vx *= 0.8;
                    if self.vx.abs() > 0.5 {
                        self.facing_left = self.vx < 0.0;
                    }
                    self.pos.x += self.vx;
                }
            }

            // Python clamps x for every state except peek/hide (they sit offscreen),
            // but always clamps y unless drag_hidden / edge_return.
            if self.cfg_bool("boundary_keep", true)
                && !matches!(self.state, PetState::DragHidden | PetState::EdgeReturn)
            {
                if !matches!(self.state, PetState::Peek | PetState::Hide) {
                    self.pos.x = self.pos.x.clamp(min_x, max_x.max(min_x));
                }
                self.pos.y = self.pos.y.clamp(min_y, max_y.max(min_y));
            }

            // Off-screen safety net (`_clamp_on_screen`), skipped while hiding/peeking.
            if !matches!(
                self.state,
                PetState::Drag
                    | PetState::DragHidden
                    | PetState::Hide
                    | PetState::Peek
                    | PetState::EdgeReturn
            ) {
                let screen_w = max_x + self.size.x;
                let screen_h = max_y + self.size.y;
                let sprite_bottom = self.pos.y + self.size.y - 10.0;
                let below_taskbar = sprite_bottom > screen_h + 4.0;
                let off_left = self.pos.x + self.size.x < min_x;
                let off_right = self.pos.x > screen_w;
                let off_top = self.pos.y + self.size.y < min_y;
                if below_taskbar || off_left || off_right || off_top {
                    self.pos.x = self.pos.x.clamp(min_x, max_x.max(min_x));
                    self.pos.y = self.pos.y.clamp(min_y, max_y.max(min_y));
                    self.vx = 0.0;
                    self.vy = 0.0;
                    if !matches!(self.state, PetState::Sleeping | PetState::Shocked) {
                        self.set_state(PetState::Idle);
                    }
                }
            }
        }

        self.particles.update();
        self.spawn_state_particles();

        if self
            .hidden_until
            .is_some_and(|until| Instant::now() >= until)
        {
            self.hidden_until = None;
            self.edge_hide_sneak_return(ctx);
        }
    }

    fn update_edge_return(&mut self) {
        let Some(phase) = self.edge_return_phase else {
            return;
        };
        match phase {
            "sneak_in" => {
                let dx = self.edge_sneak_target - self.pos.x;
                if dx.abs() > 3.0 {
                    self.pos.x += if dx > 0.0 { 4.0 } else { -4.0 };
                } else {
                    self.pos.x = self.edge_sneak_target;
                    self.edge_return_phase = Some("pause");
                    self.edge_return_timer = 0.0;
                }
            }
            "pause" => {
                self.edge_return_timer += 0.016;
                if self.edge_return_timer > 1.4 {
                    self.edge_return_phase = Some("jump_scare");
                }
            }
            "jump_scare" => {
                let dx = self.edge_jump - self.pos.x;
                if dx.abs() > 10.0 {
                    self.pos.x += dx * 0.45;
                } else {
                    self.pos.x = self.edge_jump;
                    self.finish_edge_jump_scare();
                }
            }
            _ => {}
        }
    }

    fn finish_edge_jump_scare(&mut self) {
        let msg = match self.language().as_str() {
            "en" => "😲 BOO! Did I scare you?",
            "bn" => "😲 ভূত! চমকে গেলে তো!",
            _ => "😲 BOO! চমকে গেলে? / Did I scare you?",
        };
        self.particles.add_lightning_bolt(
            &mut self.rng,
            self.size.x / 2.0,
            self.size.y / 2.0 - 20.0,
            6,
        );
        self.particles
            .add_sparks(&mut self.rng, self.size.x / 2.0, self.size.y / 2.0, 14);
        self.set_state(PetState::Shocked);
        self.show_speech(
            msg,
            Color32::from_rgb(0xfc, 0xa5, 0xa5),
            Duration::from_millis(2800),
        );
        self.edge_return_phase = Some("done");
        self.edge_hide_side = None;
    }

    fn spawn_state_particles(&mut self) {
        let (w, h) = (self.size.x, self.size.y);
        match self.state {
            PetState::Sleeping => {
                if self.rng.chance(0.03) {
                    self.particles
                        .add_sleep_zzz(&mut self.rng, w / 2.0 + 10.0, h / 2.0 - 20.0);
                }
            }
            PetState::Drag => {
                if self.rng.chance(0.2) {
                    let ox = self.rng.randint(-15, 15) as f32;
                    self.particles
                        .add_dizzy_stars(&mut self.rng, w / 2.0 + ox, h / 2.0 - 40.0, 1);
                }
            }
            PetState::Dance => {
                if self.rng.chance(0.15) {
                    self.particles
                        .add_rainbow_ribbon(&mut self.rng, w / 2.0, h / 2.0, 6);
                }
            }
            PetState::Crying => {
                if self.rng.chance(0.15) {
                    self.particles
                        .add_teardrops(&mut self.rng, w / 2.0, h / 2.0 - 20.0, 2);
                }
            }
            PetState::Idle | PetState::Study | PetState::Tea | PetState::Focus => {
                if self.cfg_bool("fairy_dust_enabled", true) {
                    self.fairy_dust_timer += 1;
                    if self.fairy_dust_timer >= 6 {
                        self.fairy_dust_timer = 0;
                        let personality =
                            anika::personality_preset(&self.cfg_str("personality", "playful"));
                        let count = (2.0 * personality.particle_mult).max(1.0) as usize;
                        self.particles.add_fairy_dust(
                            &mut self.rng,
                            w / 2.0,
                            h / 2.0 - 30.0,
                            count,
                        );
                    }
                }
            }
            PetState::Action if self.rng.chance(0.3) => {
                self.particles
                    .add_magic_circle_sparkles(&mut self.rng, w / 2.0, h - 40.0, 50.0, 4);
            }
            _ => {}
        }

        match self.cfg_str("weather_mode", "none").as_str() {
            "rain" if self.rng.chance(0.4) => self.particles.add_weather_rain(&mut self.rng, w, 2),
            "snow" if self.rng.chance(0.2) => self.particles.add_weather_snow(&mut self.rng, w, 1),
            "sunny" if self.rng.chance(0.1) => {
                self.particles.add_weather_sunny(&mut self.rng, w, 1)
            }
            _ => {}
        }
    }

    // ── Break / reminders / timer ────────────────────────────────────────

    fn break_settings_tuple(&self) -> (i64, i64) {
        self.breaks.settings()
    }

    fn poll_break_settings(&mut self) {
        // Pick up timing saved by the hub / another process (Python `_poll_break_settings`).
        self.config = anika::load_config();
        let signature = (
            anika::clamp_break_interval_mins(self.cfg_i64("break_interval_mins", 30)),
            anika::clamp_break_stay_secs(self.cfg_i64("break_stay_secs", 10)),
        );
        if signature != self.break_signature {
            self.break_signature = signature;
            self.breaks.configure(signature.0, signature.1);
        }
    }

    fn poll_break_scheduler(&mut self, ctx: &egui::Context) {
        match self.breaks.poll(Instant::now()) {
            Some(BreakEvent::Show) => self.trigger_break_reminder(ctx),
            Some(BreakEvent::Hide) if self.state == PetState::Waving => {
                self.set_state(PetState::Idle);
            }
            _ => {}
        }
    }

    fn trigger_break_reminder(&mut self, ctx: &egui::Context) {
        let stay = self.cfg_i64("break_stay_secs", 10).clamp(10, 300) as u64;
        self.ensure_visible_for_alert(ctx, true);
        self.set_state(PetState::Waving);
        self.particles
            .add_hearts(&mut self.rng, self.size.x / 2.0, self.size.y / 2.0, 10);
        let msg = match self.language().as_str() {
            "en" => format!("Break time! Rest for a moment! ({stay}s)"),
            "bn" => format!("বিরতির সময়! একটু বিশ্রাম নাও! ({stay}s)"),
            _ => format!("Break time! বিরতি নাও! ({stay}s)"),
        };
        self.show_speech(
            msg,
            Color32::from_rgb(0xfb, 0xbf, 0x24),
            Duration::from_secs(stay),
        );
    }

    fn ensure_visible_for_alert(&mut self, ctx: &egui::Context, center: bool) {
        self.hidden_until = None;
        self.edge_return_phase = None;
        self.edge_hide_side = None;
        self.visible = true;
        ctx.send_viewport_cmd(egui::ViewportCommand::Visible(true));
        ctx.send_viewport_cmd(egui::ViewportCommand::Focus);
        if center {
            let monitor = self.monitor(ctx);
            self.pos = Pos2::new(
                (monitor.x - self.size.x) / 2.0,
                (monitor.y - self.size.y) / 2.0,
            );
            ctx.send_viewport_cmd(egui::ViewportCommand::OuterPosition(self.pos));
        }
    }

    fn check_session_reminder(&mut self, ctx: &egui::Context) {
        let minutes = (self.session_start.elapsed().as_secs() / 60) as i64;
        if anika::should_send_session_reminder(minutes, self.session_reminded_milestone) {
            self.session_reminded_milestone = (minutes / 60) * 60;
            self.ensure_visible_for_alert(ctx, false);
            let pending = anika::pending_count(&self.tasks);
            let msg = match self.language().as_str() {
                "en" => {
                    let mut msg =
                        format!("You've been working for {minutes} minutes!\nTake a break!");
                    if pending > 0 {
                        msg += &format!(
                            "\n{pending} task{} still open.",
                            if pending == 1 { "" } else { "s" }
                        );
                    }
                    msg
                }
                "bn" => {
                    let mut msg = format!("তুমি {minutes} মিনিট ধরে কাজ করছো!\nএকটু বিরতি নাও!");
                    if pending > 0 {
                        msg += &format!("\nএখনো {pending}টা কাজ বাকি।");
                    }
                    msg
                }
                _ => {
                    let mut msg = format!("তুমি {minutes} মিনিট ধরে কাজ করছো!\nএকটু বিরতি নাও!");
                    if pending > 0 {
                        msg += &format!("\n{pending} task still open.");
                    }
                    msg
                }
            };
            self.show_speech(
                msg,
                Color32::from_rgb(0xfb, 0xbf, 0x24),
                Duration::from_secs(5),
            );
            self.set_state(PetState::Tea);
        }
    }

    fn check_task_reminders(&mut self, ctx: &egui::Context) {
        let now = config::local_now();
        let due: Vec<usize> = self
            .tasks
            .iter()
            .enumerate()
            .filter(|(_, task)| anika::should_remind_task(&task.raw, now))
            .map(|(index, _)| index)
            .collect();
        if due.is_empty() {
            return;
        }
        for index in &due {
            if let Some(task) = self.tasks.get_mut(*index) {
                task.raw
                    .insert("reminded_at".into(), json!(now.iso_minutes()));
            }
        }
        let _ = anika::save_tasks(&self.tasks);
        self.ensure_visible_for_alert(ctx, false);
        let first = self.tasks[due[0]].text();
        let first = if first.is_empty() {
            "task".to_string()
        } else {
            first
        };
        let extra = due.len() - 1;
        let msg = match self.language().as_str() {
            "en" => {
                let mut msg = format!("Don't forget: {first}");
                if extra > 0 {
                    msg += &format!("\n+{extra} more due.");
                }
                msg
            }
            "bn" => {
                let mut msg = format!("কাজ মনে আছে? {first}");
                if extra > 0 {
                    msg += &format!("\nআরো {extra}টা কাজের সময় হয়েছে।");
                }
                msg
            }
            _ => {
                let mut msg = self.speech_bubble("task_due");
                msg += &format!("\n{first}");
                if extra > 0 {
                    msg += &format!("\n+{extra} more.");
                }
                msg
            }
        };
        let due_label = anika::format_due_label(&self.tasks[due[0]].due(), now, "");
        let msg = if due_label.is_empty() {
            msg
        } else {
            format!("{msg}\n({due_label})")
        };
        self.show_speech(
            msg,
            Color32::from_rgb(0xfd, 0xe6, 0x8a),
            Duration::from_secs(6),
        );
        self.set_state(PetState::Waving);
    }

    fn check_hourly_clock(&mut self, ctx: &egui::Context) {
        let now = config::local_now();
        if self.cfg_bool("clock_announce", true) {
            if now.hour != self.last_clock_hour {
                self.last_clock_hour = now.hour;
                if self.session_start.elapsed().as_secs() >= 120 {
                    self.ensure_visible_for_alert(ctx, false);
                    let speech = anika::get_clock_speech(&self.language(), now);
                    self.show_speech(
                        speech,
                        Color32::from_rgb(0xa7, 0x8b, 0xfa),
                        Duration::from_millis(4000),
                    );
                }
            }
        } else {
            self.last_clock_hour = now.hour;
        }
    }

    fn tick_user_timer(&mut self, ctx: &egui::Context) {
        let Some(event) = self.timer.tick() else {
            return;
        };
        match event {
            TimerEvent::PomodoroWorkDone => {
                let count = self.cfg_i64("pomodoro_count", 0) + 1;
                self.set_config("pomodoro_count", json!(count));
                self.particles.add_fireworks_burst(
                    &mut self.rng,
                    self.size.x / 2.0,
                    self.size.y / 2.0,
                    20,
                );
                let text = self.speech_bubble("pomodoro_done");
                self.show_speech(
                    text,
                    Color32::from_rgb(0xfd, 0xe6, 0x8a),
                    Duration::from_secs(5),
                );
                let suggestion = self.speech_bubble("break_suggestion");
                self.show_speech(
                    suggestion,
                    Color32::from_rgb(0xbb, 0xf7, 0xd0),
                    Duration::from_secs(5),
                );
            }
            TimerEvent::PomodoroBreakDone => {
                let text = self.speech_bubble("alarm");
                self.show_speech(
                    text,
                    Color32::from_rgb(0xfd, 0xe6, 0x8a),
                    Duration::from_secs(5),
                );
            }
            TimerEvent::Finished { .. } => {
                self.ensure_visible_for_alert(ctx, false);
                self.set_state(PetState::Waving);
                self.particles
                    .add_sparks(&mut self.rng, self.size.x / 2.0, self.size.y / 2.0, 30);
                let text = self.speech_bubble("alarm");
                self.show_speech(
                    text,
                    Color32::from_rgb(0xfd, 0xe6, 0x8a),
                    Duration::from_secs(5),
                );
            }
        }
    }

    // ── Interactions ─────────────────────────────────────────────────────

    fn begin_drag(&mut self) {
        self.is_dragging = true;
        self.drag_cursor_offscreen = false;
        self.drag_exit_side = None;
        self.drag_init = self.pos;
        self.set_state(PetState::Drag);
        self.speech = None;
        let text = self.speech_bubble("drag");
        self.show_speech(
            text,
            Color32::from_rgb(0x33, 0x33, 0x33),
            Duration::from_millis(1500),
        );
    }

    fn on_drag(&mut self, ctx: &egui::Context, delta: Vec2) {
        if !self.is_dragging {
            return;
        }
        self.pos += delta;
        let (min_x, min_y, max_x, max_y) = self.bounds(ctx);
        if self.cfg_bool("boundary_keep", true) {
            // egui reports the pointer inside the viewport; add the window origin to
            // approximate the absolute screen position Python reads via `_safe_pointer_xy`.
            let hover = ctx.input(|input| input.pointer.hover_pos());
            let (px, py) = match hover {
                Some(p) => (self.pos.x + p.x, self.pos.y + p.y),
                None => (self.pos.x, self.pos.y),
            };
            let exit_side = edge_hide::pointer_exit_side(px, py, min_x, min_y, max_x, max_y);
            let allow_offscreen = self.cfg_bool("edge_hide_enabled", true) && exit_side.is_some();
            if allow_offscreen {
                self.drag_cursor_offscreen = true;
                self.drag_exit_side = exit_side;
                let peek = (BASE_SPRITE_HEIGHT * self.scale() * 0.08).max(28.0);
                match exit_side {
                    Some("left") => self.pos.x = self.pos.x.max(min_x - self.size.x + peek),
                    Some("right") => self.pos.x = self.pos.x.min(max_x - peek),
                    Some("top") => self.pos.y = self.pos.y.max(min_y - self.size.y + peek),
                    _ => {}
                }
                self.pos.y = self.pos.y.min(max_y);
            } else {
                self.pos.x = self.pos.x.clamp(min_x, max_x.max(min_x));
                self.pos.y = self.pos.y.clamp(min_y, max_y.max(min_y));
            }
        }
        ctx.send_viewport_cmd(egui::ViewportCommand::OuterPosition(self.pos));
    }

    fn stop_drag(&mut self, ctx: &egui::Context) {
        self.is_dragging = false;
        let now = Instant::now();
        self.session.record_interaction(now);
        let _ = self.session.save();

        if self.session.is_rapid_clicking(now) {
            self.trigger_annoyed();
            return;
        }

        let dist = (self.pos - self.drag_init).length().abs();
        if dist < 5.0 {
            self.on_click();
            return;
        }

        let (min_x, min_y, max_x, max_y) = self.bounds(ctx);
        let floor_y = min_y + self.size.y;
        let sprite = BASE_SPRITE_HEIGHT * self.scale();
        let threshold = edge_hide::hide_threshold_px(
            sprite,
            self.cfg_f64("edge_hide_offscreen_frac", 0.85) as f32,
        );
        let (sl, st, sr, sb) = edge_hide::sprite_screen_bounds(
            self.pos.x,
            self.pos.y,
            self.size.x,
            self.size.y,
            sprite,
            sprite,
        );
        let (left_off, right_off, top_off, _) = edge_hide::sprite_offscreen_amounts(
            sl,
            st,
            sr,
            sb,
            min_x,
            min_y,
            max_x + self.size.x,
            floor_y,
        );
        let at_taskbar = self.pos.y >= max_y - 6.0;
        let classification = edge_hide::classify_edge_hide(
            self.cfg_bool("edge_hide_enabled", true),
            self.drag_cursor_offscreen,
            self.drag_exit_side,
            dist,
            80.0,
            left_off,
            right_off,
            top_off,
            threshold,
            at_taskbar,
        );
        match classification {
            Some(EdgeHide::Taskbar) => self.anchor_on_taskbar(ctx),
            Some(EdgeHide::HideLeft) => self.begin_side_edge_hide(ctx, "left"),
            Some(EdgeHide::HideRight) => self.begin_side_edge_hide(ctx, "right"),
            Some(EdgeHide::HideTop) => self.begin_side_edge_hide(ctx, "top"),
            None => {
                self.is_anchored = false;
                self.set_state(PetState::Idle);
            }
        }
    }

    fn on_click(&mut self) {
        self.particles
            .add_sparks(&mut self.rng, self.size.x / 2.0, self.size.y / 2.0, 10);
        let roll = self.rng.f64();
        if roll < 0.25 {
            self.set_state(PetState::Blush);
        } else if roll < 0.45 {
            self.set_state(PetState::Laugh);
        } else if roll < 0.60 {
            self.set_state(PetState::Dance);
        } else if roll < 0.75 {
            self.set_state(PetState::Broom);
        } else if roll < 0.90 {
            self.set_state(PetState::Action);
        } else {
            self.set_state(PetState::Shocked);
        }
    }

    fn on_double_click(&mut self) {
        self.happy_time = 3.0;
        self.squash_y = 0.80;
        self.squash_x = 1.15;
        self.particles.add_hearts(
            &mut self.rng,
            self.size.x / 2.0,
            self.size.y / 2.0 - 20.0,
            8,
        );
        self.particles
            .add_fairy_dust(&mut self.rng, self.size.x / 2.0, self.size.y / 2.0, 5);
        let msgs: [&str; 3] = match self.language().as_str() {
            "bn" => [
                "🥰 আহ~ মাথায় হাত দিলে ভালো লাগে!",
                "💕 আরো করো! আরো!",
                "😊 তুমি খুব ভালো!",
            ],
            "en" => [
                "🥰 Ahh~ I love head pats!",
                "💕 More! Don't stop!",
                "😊 You are so sweet!",
            ],
            _ => [
                "🥰 আহ~ এভাবে মাথায় হাত দিলে ভালো লাগে!\n(Ahh~ head pats feel nice!)",
                "💕 আরো করো! আরো!\n(More! More pats!)",
                "😊 তুমি খুব ভালো!\n(You are so kind!)",
            ],
        };
        let text = *self.rng.choice(&msgs);
        self.show_speech(
            text,
            Color32::from_rgb(0xfd, 0xa4, 0xaf),
            Duration::from_millis(2500),
        );
    }

    fn trigger_annoyed(&mut self) {
        self.particles.add_lightning_bolt(
            &mut self.rng,
            self.size.x / 2.0,
            self.size.y / 2.0 - 20.0,
            5,
        );
        self.particles
            .add_sparks(&mut self.rng, self.size.x / 2.0, self.size.y / 2.0, 8);
        let text = self.speech_bubble("annoyed");
        self.show_speech(
            text,
            Color32::from_rgb(0xef, 0x44, 0x44),
            Duration::from_secs(3),
        );
        self.set_state(PetState::Shocked);
    }

    fn anchor_on_taskbar(&mut self, ctx: &egui::Context) {
        let (min_x, _, max_x, max_y) = self.bounds(ctx);
        self.is_anchored = true;
        self.on_window_perch = false;
        self.vx = 0.0;
        self.vy = 0.0;
        self.pos.x = self.pos.x.clamp(min_x, max_x.max(min_x));
        self.pos.y = max_y;
        ctx.send_viewport_cmd(egui::ViewportCommand::OuterPosition(self.pos));
        self.set_state(PetState::Tea);
        self.show_speech(
            "আমি এখানেই বসে থাকবো!\n(I'll sit right here above the taskbar!)",
            Color32::from_rgb(0xbb, 0xf7, 0xd0),
            Duration::from_millis(2500),
        );
    }

    fn begin_side_edge_hide(&mut self, ctx: &egui::Context, side: &'static str) {
        self.edge_hide_side = Some(side);
        self.is_anchored = false;
        self.on_window_perch = false;
        self.vx = 0.0;
        self.vy = 0.0;
        let (min_x, min_y, max_x, _) = self.bounds(ctx);
        match side {
            "left" => {
                self.pos.x = min_x - self.size.x + 5.0;
                self.facing_left = false;
            }
            "right" => {
                self.pos.x = max_x + self.size.x - 5.0;
                self.facing_left = true;
            }
            _ => {
                self.pos.y = min_y - self.size.y + 5.0;
            }
        }
        self.speech = None;
        self.set_state(PetState::DragHidden);
        let delay = (self.cfg_i64("edge_hide_mins", 5).clamp(1, 60) as u64) * 60;
        self.hidden_until = Some(Instant::now() + Duration::from_secs(delay));
        ctx.send_viewport_cmd(egui::ViewportCommand::OuterPosition(self.pos));
        ctx.send_viewport_cmd(egui::ViewportCommand::Visible(false));
        self.visible = false;
    }

    fn edge_hide_sneak_return(&mut self, ctx: &egui::Context) {
        if self.state != PetState::DragHidden {
            return;
        }
        let side = self.edge_hide_side.unwrap_or("left");
        let (min_x, _, max_x, _) = self.bounds(ctx);
        self.edge_return_phase = Some("sneak_in");
        self.edge_return_timer = 0.0;
        let sneak = (self.size.x / 2.0).clamp(90.0, 160.0);
        match side {
            "left" => {
                self.pos.x = min_x - self.size.x + 8.0;
                self.edge_sneak_target = min_x - self.size.x + sneak;
                self.edge_jump = (min_x + 40.0).min(max_x);
                self.facing_left = false;
            }
            "right" => {
                self.pos.x = max_x + self.size.x - 8.0;
                self.edge_sneak_target = max_x + self.size.x - sneak;
                self.edge_jump = (max_x - 40.0).max(min_x);
                self.facing_left = true;
            }
            _ => {}
        }
        self.vx = 0.0;
        self.vy = 0.0;
        self.set_state(PetState::EdgeReturn);
        self.visible = true;
        ctx.send_viewport_cmd(egui::ViewportCommand::Visible(true));
        ctx.send_viewport_cmd(egui::ViewportCommand::OuterPosition(self.pos));
    }

    fn toggle_visibility(&mut self, ctx: &egui::Context) {
        self.visible = !self.visible;
        ctx.send_viewport_cmd(egui::ViewportCommand::Visible(self.visible));
    }

    fn trigger_magic_clean(&mut self) {
        self.set_state(PetState::Action);
        self.show_speech(
            "🧹 জাদুমন্ত্রে মেমরি সাফ!\n(Memory cleared with magic!)",
            Color32::from_rgb(0xa7, 0x8b, 0xfa),
            Duration::from_millis(3500),
        );
    }

    fn run_menu_action(&mut self, action: &str, ctx: &egui::Context) {
        match action {
            "spellbook" | "today" => self.panel = Panel::Today,
            "timer" | "workday" => self.panel = Panel::Workday,
            "magic_clean" => self.trigger_magic_clean(),
            "settings" => self.panel = Panel::Settings,
            "show" => {
                self.visible = true;
                ctx.send_viewport_cmd(egui::ViewportCommand::Visible(true));
            }
            "hide" => {
                self.visible = false;
                ctx.send_viewport_cmd(egui::ViewportCommand::Visible(false));
            }
            "quit" => self.quit(ctx),
            other => {
                if let Some(state) = PetState::from_action(other) {
                    self.set_state(state);
                }
            }
        }
    }

    fn quit(&mut self, ctx: &egui::Context) {
        self.save();
        self.speech = None;
        self.particles.clear();
        self.quit_requested = true;
        ctx.send_viewport_cmd(egui::ViewportCommand::Close);
    }

    // ── Rendering ────────────────────────────────────────────────────────

    fn image_key(&self) -> Option<&'static str> {
        Some(match self.state {
            PetState::Drag => "dragged",
            PetState::Action => "action",
            PetState::Sleeping => "sleeping",
            PetState::Blush => "blush",
            PetState::Laugh => "laugh",
            PetState::Shocked => "shocked",
            PetState::Peek | PetState::Hide | PetState::EdgeReturn => "peek",
            PetState::Focus => "focus",
            PetState::Chase => {
                if (self.anim_time * 3.0) as i32 % 2 == 0 {
                    "walk1"
                } else {
                    "walk2"
                }
            }
            PetState::Dance => {
                if self.anim_time < 0.5 {
                    "dance_static"
                } else {
                    match ((self.anim_time - 0.5) * 2.0) as i32 % 4 {
                        0 => "dance_0",
                        1 => "dance_1",
                        2 => "dance_2",
                        _ => "dance_3",
                    }
                }
            }
            PetState::Study => "study",
            PetState::Tea => "tea",
            PetState::Broom => "broom",
            PetState::Waving => "waving",
            PetState::Crying => "crying",
            PetState::Eating => "eating",
            PetState::Happy => "happy",
            PetState::DragHidden => return None,
            PetState::Idle => {
                if self.happy_time > 0.0 {
                    "happy"
                } else {
                    "idle"
                }
            }
        })
    }

    fn render_pet(&mut self, ctx: &egui::Context, ui: &mut egui::Ui, rect: Rect) {
        let painter = ui.painter_at(rect);
        let scale = self.scale();
        let mut head_y = rect.min.y + rect.height() * 0.55;
        if let Some(key) = self.image_key() {
            let flip = !self.facing_left;
            if let Some(texture) =
                self.assets
                    .texture(ctx, key, scale, flip, self.squash_x, self.squash_y)
            {
                let size = texture.size_vec2();
                let char_h = size.y;
                let bob = self.bob(scale);
                let center = Pos2::new(
                    rect.width() / 2.0,
                    rect.height() - char_h / 2.0 - 10.0 + bob,
                );
                let image_rect = Rect::from_center_size(rect.min + center.to_vec2(), size);
                let opacity = (self.cfg_f64("opacity", 1.0).clamp(0.2, 1.0) * 255.0) as u8;
                head_y = image_rect.min.y;
                painter.image(
                    texture.id(),
                    image_rect,
                    Rect::from_min_max(Pos2::ZERO, Pos2::new(1.0, 1.0)),
                    Color32::from_white_alpha(opacity),
                );
            }
        }
        self.particles.render(&painter, rect.min);
        if let Some(speech) = &self.speech {
            if Instant::now() < speech.until {
                let fill = speech.color;
                let text_color = if fill.r() > 250 && fill.g() > 250 && fill.b() > 250 {
                    Color32::from_rgb(0x2d, 0x1b, 0x5e)
                } else {
                    Color32::from_rgb(0x1e, 0x1b, 0x4b)
                };
                let galley = painter.layout(
                    speech.text.clone(),
                    FontId::proportional(13.0),
                    text_color,
                    (self.size.x - 24.0).max(80.0),
                );
                let text_size = galley.size();
                let bubble = Rect::from_min_size(
                    Pos2::new(rect.width() / 2.0 - text_size.x / 2.0 - 8.0, 14.0),
                    Vec2::new(text_size.x + 16.0, text_size.y + 12.0),
                );
                let outline = Color32::from_rgb(
                    fill.r().saturating_sub(40),
                    fill.g().saturating_sub(40),
                    fill.b().saturating_sub(40),
                );
                // Python `show_speech_bubble` pointer: a triangle from the
                // bubble's bottom center down toward the character's head.
                let tip_x = bubble.center().x;
                let tip_y = (head_y - 4.0 * scale).max(bubble.max.y + 12.0);
                let pointer_w = 8.0 * scale;
                painter.add(egui::Shape::convex_polygon(
                    vec![
                        Pos2::new(tip_x - pointer_w, bubble.max.y - 1.0),
                        Pos2::new(tip_x, tip_y),
                        Pos2::new(tip_x + pointer_w, bubble.max.y - 1.0),
                    ],
                    fill,
                    egui::Stroke::new(1.0_f32, outline),
                ));
                painter.rect_filled(bubble, egui::CornerRadius::same(10), fill);
                painter.rect_stroke(
                    bubble,
                    egui::CornerRadius::same(10),
                    egui::Stroke::new(1.0_f32, outline),
                    egui::StrokeKind::Inside,
                );
                painter.galley(bubble.min + Vec2::new(8.0, 6.0), galley, text_color);
            }
        }
    }

    fn bob(&self, scale: f32) -> f32 {
        let t = self.anim_time;
        match self.state {
            PetState::Idle | PetState::Study | PetState::Tea | PetState::Focus => {
                t.sin() * 3.0 * scale
            }
            PetState::Chase => (t * 4.0).sin().abs() * 4.0 * scale,
            PetState::Dance => (t * 4.0).sin().abs() * 6.0 * scale,
            PetState::Broom => (t * 3.0).sin() * 5.0 * scale,
            _ => 0.0,
        }
    }

    fn pet_panel(&mut self, ctx: &egui::Context, ui: &mut egui::Ui, rect: Rect) {
        let response = ui.allocate_rect(rect, egui::Sense::click_and_drag());
        if response.drag_started() {
            self.begin_drag();
        }
        if response.dragged() {
            self.on_drag(ctx, response.drag_delta());
        }
        if response.drag_stopped() {
            self.stop_drag(ctx);
        }
        if response.double_clicked() {
            self.on_double_click();
        } else if response.clicked() {
            self.session.record_interaction(Instant::now());
            let _ = self.session.save();
            self.on_click();
        }

        let mut action: Option<String> = None;
        response.context_menu(|ui| {
            for (key, label) in menu_actions::PET_TOOL_ACTIONS.iter() {
                if ui.button(*label).clicked() {
                    action = Some((*key).to_string());
                }
            }
            ui.separator();
            if ui.button("Settings").clicked() {
                action = Some("settings".to_string());
            }
            ui.menu_button("Action", |ui| {
                for (key, label) in menu_actions::PET_FORCE_ACTIONS.iter() {
                    if ui.button(*label).clicked() {
                        action = Some((*key).to_string());
                    }
                }
            });
            ui.separator();
            if ui.button(menu_actions::PET_QUIT_ACTION.1).clicked() {
                action = Some(menu_actions::PET_QUIT_ACTION.0.to_string());
            }
        });
        if let Some(action) = action {
            self.run_menu_action(&action, ctx);
        }

        self.render_pet(ctx, ui, rect);
    }

    fn today_panel(&mut self, ui: &mut egui::Ui) {
        let palette = theme::gui_theme();
        let now = config::local_now();
        ui.horizontal(|ui| {
            ui.heading("Today");
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                let open = anika::pending_count(&self.tasks);
                let label = if open == 0 {
                    "All clear".to_string()
                } else {
                    format!("{open} left")
                };
                ui.colored_label(palette.text_dim, label);
            });
        });
        ui.colored_label(palette.text, anika::workday_headline(now));
        ui.colored_label(palette.text_dim, anika::workday_subline(now));
        ui.separator();

        let selected_label = anika::due_label_for(&self.new_task_slot).unwrap_or("Afternoon");
        ui.horizontal(|ui| {
            ui.add(
                egui::TextEdit::singleline(&mut self.new_task_text)
                    .hint_text("What needs to get done?")
                    .desired_width(160.0),
            );
            egui::ComboBox::from_id_salt("slot")
                .selected_text(selected_label)
                .show_ui(ui, |ui| {
                    for (key, label) in anika::DUE_PRESETS.iter() {
                        ui.selectable_value(&mut self.new_task_slot, (*key).to_string(), *label);
                    }
                });
            ui.add(
                egui::TextEdit::singleline(&mut self.new_task_clock)
                    .hint_text("3:30")
                    .desired_width(46.0),
            );
            egui::ComboBox::from_id_salt("meridian")
                .selected_text(self.new_task_meridian.clone())
                .show_ui(ui, |ui| {
                    ui.selectable_value(&mut self.new_task_meridian, "AM".to_string(), "AM");
                    ui.selectable_value(&mut self.new_task_meridian, "PM".to_string(), "PM");
                });
            if ui.button("Add").clicked() {
                self.add_task(now);
            }
        });
        if !self.new_task_clock.trim().is_empty() {
            let preview = self.composer_preview(now);
            ui.colored_label(palette.text_dim, preview);
        }
        ui.separator();

        let mut toggle: Option<usize> = None;
        let mut delete: Option<usize> = None;
        let mut move_to: Option<(usize, String)> = None;
        let live_slot = anika::default_task_slot(now).to_string();
        for (key, title) in anika::WORKDAY_BUCKETS.iter() {
            let indices: Vec<usize> = self
                .tasks
                .iter()
                .enumerate()
                .filter(|(_, task)| anika::task_workday_bucket(&task.raw, now) == *key)
                .map(|(index, _)| index)
                .collect();
            if indices.is_empty() {
                continue;
            }
            let header = if *key == live_slot {
                format!("{title}  ·  now")
            } else {
                (*title).to_string()
            };
            ui.colored_label(palette.text_dim, egui::RichText::new(header).strong());
            for index in indices {
                let task = &self.tasks[index];
                let done = task.done();
                let text = task.text();
                let when = anika::format_task_when(&task.raw, now);
                let slot = task.slot();
                ui.horizontal(|ui| {
                    let mut checked = done;
                    if ui.checkbox(&mut checked, "").changed() {
                        toggle = Some(index);
                    }
                    let label = if text.is_empty() {
                        "Task".to_string()
                    } else {
                        text
                    };
                    if done {
                        ui.colored_label(palette.text_dim, label);
                    } else {
                        ui.colored_label(palette.text, label);
                    }
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if ui.small_button("✕").clicked() {
                            delete = Some(index);
                        }
                        if !when.is_empty() {
                            let color = if when.starts_with("Overdue") && !done {
                                palette.danger
                            } else {
                                palette.text_dim
                            };
                            ui.colored_label(color, when);
                        }
                        if !done {
                            let move_label = anika::due_label_for(&slot).unwrap_or("Afternoon");
                            egui::ComboBox::from_id_salt(("move", index))
                                .selected_text(move_label)
                                .width(92.0)
                                .show_ui(ui, |ui| {
                                    for (k, l) in anika::DUE_PRESETS.iter() {
                                        if ui.selectable_label(slot == *k, *l).clicked() {
                                            move_to = Some((index, (*k).to_string()));
                                        }
                                    }
                                });
                        }
                    });
                });
            }
        }

        if let Some(index) = toggle {
            anika::toggle_task(&mut self.tasks, index);
            let _ = anika::save_tasks(&self.tasks);
        }
        if let Some(index) = delete {
            anika::delete_task(&mut self.tasks, index);
            let _ = anika::save_tasks(&self.tasks);
        }
        if let Some((index, key)) = move_to {
            anika::move_task(&mut self.tasks, index, &key, now);
            let _ = anika::save_tasks(&self.tasks);
        }

        ui.separator();
        ui.horizontal(|ui| {
            let has_done = self.tasks.iter().any(Task::done);
            if ui
                .add_enabled(has_done, egui::Button::new("Clear done"))
                .clicked()
            {
                anika::clear_done(&mut self.tasks);
                let _ = anika::save_tasks(&self.tasks);
            }
            if ui.button("Back").clicked() {
                self.panel = Panel::Pet;
            }
        });
    }

    fn composer_preview(&self, now: LocalDateTime) -> String {
        let clock_text = self.new_task_clock.trim();
        if !clock_text.is_empty()
            && anika::parse_clock_text(clock_text, now, &self.new_task_meridian).is_none()
        {
            return "Use a time like 3:30".to_string();
        }
        let (due, _) = anika::due_from_slot_and_clock(
            &self.new_task_slot,
            clock_text,
            now,
            &self.new_task_meridian,
        );
        anika::due_preview_label(&due, now)
    }

    fn add_task(&mut self, now: LocalDateTime) {
        let text = self.new_task_text.trim().to_string();
        if text.is_empty() {
            return;
        }
        let clock_trimmed = self.new_task_clock.trim();
        if !clock_trimmed.is_empty()
            && anika::parse_clock_text(clock_trimmed, now, &self.new_task_meridian).is_none()
        {
            return;
        }
        let (due, slot) = anika::due_from_slot_and_clock(
            &self.new_task_slot,
            clock_trimmed,
            now,
            &self.new_task_meridian,
        );
        let (clock_text, meridian) =
            match anika::parse_clock_text(clock_trimmed, now, &self.new_task_meridian) {
                Some(parsed) => parsed.clock_display_parts(),
                None => (clock_trimmed.to_string(), self.new_task_meridian.clone()),
            };
        let task = anika::build_task(
            &text,
            &slot,
            &clock_text,
            &meridian,
            &due,
            &now.iso_minutes(),
        );
        anika::add_task(&mut self.tasks, task);
        let _ = anika::save_tasks(&self.tasks);
        self.new_task_text.clear();
        self.new_task_clock.clear();
        self.new_task_slot = anika::default_task_slot(now).to_string();
        self.new_task_meridian =
            anika::default_meridian(now, anika::default_task_slot(now)).to_string();
    }

    fn workday_panel(&mut self, ui: &mut egui::Ui) {
        let palette = theme::gui_theme();
        let now = config::local_now();
        ui.heading("Workday");
        ui.colored_label(palette.text, now.format_clock_label(false));
        ui.colored_label(palette.text_dim, anika::workday_headline(now));
        ui.colored_label(palette.text_dim, anika::workday_subline(now));
        ui.separator();

        let suggested = anika::suggested_workday_block(now);
        ui.horizontal_wrapped(|ui| {
            for (name, secs, _, _) in anika::WORKDAY_TIMER_PRESETS.iter() {
                let mark = if *name == suggested { " ·" } else { "" };
                let label = format!("{name}{mark}\n{}m", *secs / 60);
                if ui.button(label).clicked() {
                    self.timer.apply_workday(name);
                }
            }
        });

        ui.horizontal(|ui| {
            ui.label("Custom");
            ui.add(egui::DragValue::new(&mut self.custom_timer_mins).range(1..=180));
            ui.label("min");
            if ui.button("Set").clicked() {
                let minutes = self.timer.apply_custom(self.custom_timer_mins as f64);
                self.set_config("last_custom_timer_mins", json!(minutes));
            }
        });

        let snapshot = self.timer.snapshot(self.cfg_i64("pomodoro_count", 0));
        let remaining = snapshot
            .get("remaining")
            .and_then(Value::as_i64)
            .unwrap_or(0);
        let total = snapshot.get("total").and_then(Value::as_i64).unwrap_or(0);
        let label = snapshot
            .get("label")
            .and_then(Value::as_str)
            .unwrap_or("Focus")
            .to_string();
        ui.colored_label(
            palette.text,
            format!("{:02}:{:02}  {label}", remaining / 60, remaining % 60),
        );
        if remaining > 0 {
            ui.colored_label(palette.text_dim, anika::ends_at_label(remaining, now));
        } else {
            ui.colored_label(palette.text_dim, "Pick a block, then start");
        }
        let count = self.cfg_i64("pomodoro_count", 0);
        ui.colored_label(
            palette.text_dim,
            format!(
                "{count} focus block{} today",
                if count == 1 { "" } else { "s" }
            ),
        );

        let control = if self.timer.running {
            "Pause"
        } else if remaining > 0 && remaining < total {
            "Resume"
        } else {
            "Start"
        };
        ui.horizontal(|ui| {
            if ui.button(control).clicked() {
                self.timer.toggle();
            }
            if ui.button("Back").clicked() {
                self.panel = Panel::Pet;
            }
        });
    }

    fn settings_panel(&mut self, ui: &mut egui::Ui) {
        let palette = theme::gui_theme();
        ui.heading("Anika");
        ui.colored_label(palette.text_dim, "Desktop assistant settings");
        egui::ScrollArea::vertical().show(ui, |ui| {
            let mut scale = self.cfg_f64("scale", 1.4);
            if ui
                .add(egui::Slider::new(&mut scale, 0.5..=2.5).text("Size"))
                .changed()
            {
                self.set_config("scale", json!((scale * 10.0).round() / 10.0));
                self.update_dimensions();
                self.assets.clear_cache();
            }
            let mut opacity = self.cfg_f64("opacity", 1.0);
            if ui
                .add(egui::Slider::new(&mut opacity, 0.2..=1.0).text("Opacity"))
                .changed()
            {
                self.set_config("opacity", json!(opacity));
            }

            let mut language = self.language();
            ui.horizontal(|ui| {
                ui.label("Language");
                for (key, label) in config::LANG_LABELS.iter() {
                    ui.selectable_value(&mut language, (*key).to_string(), *label);
                }
            });
            if language != self.language() {
                self.set_config("language", json!(language));
            }

            let mut personality = self.cfg_str("personality", "playful");
            ui.horizontal(|ui| {
                ui.label("Personality");
                for name in ["energetic", "calm", "shy", "mischievous", "playful"] {
                    ui.selectable_value(&mut personality, name.to_string(), capitalize(name));
                }
            });
            if personality != self.cfg_str("personality", "playful") {
                self.set_config("personality", json!(personality.clone()));
            }
            ui.colored_label(
                palette.text_dim,
                anika::personality_preset(&personality).description,
            );

            let mut dust = self.cfg_bool("fairy_dust_enabled", true);
            if ui.checkbox(&mut dust, "Idle sparkles").changed() {
                self.set_config("fairy_dust_enabled", json!(dust));
            }
            let mut trail = self.cfg_bool("magic_trail_enabled", true);
            if ui.checkbox(&mut trail, "Movement trail").changed() {
                self.set_config("magic_trail_enabled", json!(trail));
            }
            let mut weather = self.cfg_str("weather_mode", "none");
            ui.horizontal(|ui| {
                ui.label("Weather");
                for (key, label) in config::WEATHER_LABELS.iter() {
                    ui.selectable_value(&mut weather, (*key).to_string(), *label);
                }
            });
            if weather != self.cfg_str("weather_mode", "none") {
                self.set_config("weather_mode", json!(weather));
            }

            ui.separator();
            let mut gravity = self.cfg_bool("gravity_enabled", true);
            if ui.checkbox(&mut gravity, "Gravity").changed() {
                self.set_config("gravity_enabled", json!(gravity));
                if !gravity {
                    self.vy = 0.0;
                }
            }
            let mut boundary = self.cfg_bool("boundary_keep", true);
            if ui.checkbox(&mut boundary, "Keep on screen").changed() {
                self.set_config("boundary_keep", json!(boundary));
            }
            let mut clock = self.cfg_bool("clock_announce", true);
            if ui.checkbox(&mut clock, "Announce the hour").changed() {
                self.set_config("clock_announce", json!(clock));
            }

            ui.separator();
            let mut edge = self.cfg_bool("edge_hide_enabled", true);
            if ui.checkbox(&mut edge, "Enable edge hide").changed() {
                self.set_config("edge_hide_enabled", json!(edge));
            }
            let mut edge_mins = self.cfg_i64("edge_hide_mins", 5);
            if ui
                .add(egui::Slider::new(&mut edge_mins, 1..=60).text("Stay hidden (min)"))
                .changed()
            {
                self.set_config("edge_hide_mins", json!(edge_mins));
            }

            ui.separator();
            let interval =
                anika::clamp_break_interval_mins(self.cfg_i64("break_interval_mins", 30));
            let mut reminders = interval > 0;
            if ui
                .checkbox(&mut reminders, "Enable break reminders")
                .changed()
            {
                let value = if reminders {
                    if interval == 0 {
                        30
                    } else {
                        interval
                    }
                } else {
                    0
                };
                self.set_config("break_interval_mins", json!(value));
                self.breaks
                    .configure(value, self.cfg_i64("break_stay_secs", 10));
            }
            if reminders {
                let mut slider = if interval == 0 { 30 } else { interval };
                if ui
                    .add(egui::Slider::new(&mut slider, 1..=120).text("Every (min)"))
                    .changed()
                {
                    self.set_config("break_interval_mins", json!(slider));
                    self.breaks
                        .configure(slider, self.cfg_i64("break_stay_secs", 10));
                }
            }
            let mut stay = anika::clamp_break_stay_secs(self.cfg_i64("break_stay_secs", 10));
            if ui
                .add(egui::Slider::new(&mut stay, 10..=300).text("Stay visible (sec)"))
                .changed()
            {
                self.set_config("break_stay_secs", json!(stay));
                self.breaks
                    .configure(self.cfg_i64("break_interval_mins", 30), stay);
            }
            if ui.button("Test reminder").clicked() {
                self.trigger_break_reminder(ui.ctx());
            }

            ui.separator();
            if ui.button("Done").clicked() {
                self.panel = Panel::Pet;
            }
        });
    }
}

fn capitalize(value: &str) -> String {
    let mut chars = value.chars();
    match chars.next() {
        Some(first) => first.to_uppercase().collect::<String>() + chars.as_str(),
        None => String::new(),
    }
}

impl eframe::App for AnikaApp {
    fn clear_color(&self, _visuals: &egui::Visuals) -> [f32; 4] {
        let color = if self.panel == Panel::Pet {
            Color32::TRANSPARENT
        } else {
            theme::gui_theme().bg
        };
        color.to_normalized_gamma_f32()
    }

    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        let now = Instant::now();
        let dt = (now - self.last_update).as_secs_f32().clamp(0.0, 0.1);
        self.last_update = now;

        if ctx.input(|input| !input.events.is_empty()) {
            self.last_activity = now;
        }

        // IPC focus request from the hub.
        if anika::take_focus_request() {
            self.ensure_visible_for_alert(ctx, false);
        }
        // Global hotkey (Ctrl+Shift+M by default).
        if let Some(hotkeys) = &self.hotkeys {
            if hotkeys.poll() {
                self.toggle_visibility(ctx);
            }
        }
        // Tray menu events.
        while let Ok(event) = tray_icon::menu::MenuEvent::receiver().try_recv() {
            self.run_menu_action(event.id.0.as_str(), ctx);
        }
        // Close = hide (the pet window has no decorations).
        if ctx.input(|input| input.viewport().close_requested()) {
            if self.quit_requested {
                return;
            }
            ctx.send_viewport_cmd(egui::ViewportCommand::CancelClose);
            ctx.send_viewport_cmd(egui::ViewportCommand::Visible(false));
            self.visible = false;
        }

        self.update_loop(ctx, dt);

        if now >= self.next_state_tick {
            self.state_machine_tick(now);
            let delay = self.rng.randint(3000, 7000) as u64;
            self.next_state_tick = now + Duration::from_millis(delay);
        }
        if now.duration_since(self.last_session_check) >= Duration::from_secs(60) {
            self.last_session_check = now;
            self.check_session_reminder(ctx);
        }
        if now.duration_since(self.last_task_check) >= Duration::from_secs(60) {
            self.last_task_check = now;
            self.check_task_reminders(ctx);
        }
        if now.duration_since(self.last_clock_check) >= Duration::from_secs(20) {
            self.last_clock_check = now;
            self.check_hourly_clock(ctx);
        }
        if now.duration_since(self.last_break_poll) >= Duration::from_secs(30) {
            self.last_break_poll = now;
            self.poll_break_settings();
        }
        if self.timer.running && now.duration_since(self.last_timer_tick) >= Duration::from_secs(1)
        {
            self.last_timer_tick = now;
            self.tick_user_timer(ctx);
        }
        self.poll_break_scheduler(ctx);

        ctx.send_viewport_cmd(egui::ViewportCommand::OuterPosition(self.pos));
        ctx.send_viewport_cmd(egui::ViewportCommand::InnerSize(self.size));

        // Python keys the pet canvas out with `-transparentcolor`. Only the
        // settings, today, and workday panels have a solid page behind them.
        // (Click-through on the keyed areas is not reproducible in
        // egui/winit — see PARITY.md, deviation "pet click-through".)
        let fill = if self.panel == Panel::Pet {
            Color32::TRANSPARENT
        } else {
            theme::gui_theme().bg
        };
        let frame = egui::Frame::NONE.fill(fill);
        egui::CentralPanel::default().frame(frame).show(ctx, |ui| {
            let rect = ui.max_rect();
            match self.panel {
                Panel::Pet => self.pet_panel(ctx, ui, rect),
                Panel::Today => self.today_panel(ui),
                Panel::Workday => self.workday_panel(ui),
                Panel::Settings => self.settings_panel(ui),
            }
        });

        ctx.request_repaint_after(Duration::from_millis(16));
    }
}
