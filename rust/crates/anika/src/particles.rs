//! Particle effects — a port of `anika/app/particles.py`.
//!
//! The physics and spawn parameters are copied 1:1; only the drawing backend
//! changes (egui painter instead of a Tk canvas).

use egui::{Align2, Color32, FontId, Painter, Pos2};

use crate::rng::Rng;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Shape {
    Circle,
    Rectangle,
    Heart,
    Zzz,
    Star,
    Fairy,
    Lightning,
    Ribbon,
    Firework,
    MagicDot,
}

#[derive(Debug, Clone)]
struct Particle {
    x: f32,
    y: f32,
    vx: f32,
    vy: f32,
    color: Color32,
    size: f32,
    shape: Shape,
    life: f32,
    max_life: f32,
    is_rain: bool,
}

impl Particle {
    fn update(&mut self) {
        self.x += self.vx;
        self.y += self.vy;
        match self.shape {
            Shape::Heart | Shape::Zzz => {
                self.vy -= 0.05;
                self.vx += (self.life * 0.2).sin() * 0.08;
            }
            _ if self.is_rain => self.vy += 0.2,
            Shape::Fairy => {
                self.vx += (self.life * 0.3).sin() * 0.12;
                self.vy -= 0.03;
            }
            Shape::Firework | Shape::Star => {
                self.vy += 0.12;
                self.vx *= 0.98;
            }
            Shape::MagicDot => {
                self.vy -= 0.02;
                self.vx *= 0.97;
            }
            Shape::Ribbon => {
                self.vy -= 0.04;
                self.vx *= 0.98;
            }
            Shape::Lightning => {}
            Shape::Circle | Shape::Rectangle => {}
        }
        self.life -= 1.0;
    }

    fn current_size(&self) -> f32 {
        let ratio = (self.life / self.max_life).max(0.01);
        (self.size * ratio).max(1.0)
    }
}

/// `ParticleSystem`.
pub struct ParticleSystem {
    particles: Vec<Particle>,
}

impl Default for ParticleSystem {
    fn default() -> Self {
        Self::new()
    }
}

impl ParticleSystem {
    pub fn new() -> Self {
        Self {
            particles: Vec::new(),
        }
    }

    pub fn clear(&mut self) {
        self.particles.clear();
    }

    fn push(&mut self, particle: Particle) {
        self.particles.push(particle);
    }

    /// `add_sparks`.
    pub fn add_sparks(&mut self, rng: &mut Rng, x: f32, y: f32, count: usize) {
        const COLORS: [&str; 7] = [
            "#ffd700", "#ff69b4", "#ff8c00", "#00ffff", "#ee82ee", "#a855f7", "#f43f5e",
        ];
        for _ in 0..count {
            let angle = rng.uniform(0.0, std::f64::consts::TAU);
            let speed = rng.uniform(2.0, 6.0);
            let color = hex(rng.choice(&COLORS));
            let size = rng.uniform(8.0, 18.0) as f32;
            let life = rng.randint(15, 35) as f32;
            self.push(Particle {
                x,
                y,
                vx: (angle.cos() * speed) as f32,
                vy: (angle.sin() * speed) as f32,
                color,
                size,
                shape: Shape::Star,
                life,
                max_life: life,
                is_rain: false,
            });
        }
    }

    /// `add_hearts`.
    pub fn add_hearts(&mut self, rng: &mut Rng, x: f32, y: f32, count: usize) {
        const COLORS: [&str; 5] = ["#ff4b4b", "#ff7b7b", "#ff1493", "#ff69b4", "#fb7185"];
        for _ in 0..count {
            let vx = rng.uniform(-1.2, 1.2) as f32;
            let vy = rng.uniform(-2.2, -0.6) as f32;
            let color = hex(rng.choice(&COLORS));
            let size = rng.uniform(14.0, 24.0) as f32;
            let life = rng.randint(30, 50) as f32;
            self.push(Particle {
                x,
                y,
                vx,
                vy,
                color,
                size,
                shape: Shape::Heart,
                life,
                max_life: life,
                is_rain: false,
            });
        }
    }

    /// `add_sleep_zzz`.
    pub fn add_sleep_zzz(&mut self, rng: &mut Rng, x: f32, y: f32) {
        let vx = rng.uniform(0.5, 1.5) as f32;
        let vy = rng.uniform(-1.5, -0.5) as f32;
        let size = rng.uniform(10.0, 18.0) as f32;
        let life = rng.randint(40, 65) as f32;
        self.push(Particle {
            x,
            y,
            vx,
            vy,
            color: hex("#e6e6fa"),
            size,
            shape: Shape::Zzz,
            life,
            max_life: life,
            is_rain: false,
        });
    }

    /// `add_dizzy_stars`.
    pub fn add_dizzy_stars(&mut self, rng: &mut Rng, x: f32, y: f32, count: usize) {
        for _ in 0..count {
            let angle = rng.uniform(0.0, std::f64::consts::TAU);
            let vx = (angle.cos() * 1.5) as f32;
            let vy = -rng.uniform(0.5, 1.5) as f32;
            let size = rng.uniform(6.0, 12.0) as f32;
            let life = rng.randint(15, 25) as f32;
            self.push(Particle {
                x,
                y,
                vx,
                vy,
                color: hex("#ffff33"),
                size,
                shape: Shape::Star,
                life,
                max_life: life,
                is_rain: false,
            });
        }
    }

    /// `add_weather_rain`.
    pub fn add_weather_rain(&mut self, rng: &mut Rng, width: f32, count: usize) {
        for _ in 0..count {
            let x = rng.uniform(0.0, width as f64) as f32;
            let vx = rng.uniform(-0.5, 0.5) as f32;
            let vy = rng.uniform(4.0, 7.0) as f32;
            let size = rng.uniform(4.0, 8.0) as f32;
            let life = rng.randint(30, 50) as f32;
            self.push(Particle {
                x,
                y: 0.0,
                vx,
                vy,
                color: hex("#87ceeb"),
                size,
                shape: Shape::Rectangle,
                life,
                max_life: life,
                is_rain: true,
            });
        }
    }

    /// `add_weather_snow`.
    pub fn add_weather_snow(&mut self, rng: &mut Rng, width: f32, count: usize) {
        for _ in 0..count {
            let x = rng.uniform(0.0, width as f64) as f32;
            let vx = rng.uniform(-1.0, 1.0) as f32;
            let vy = rng.uniform(1.0, 2.5) as f32;
            let size = rng.uniform(4.0, 10.0) as f32;
            let life = rng.randint(60, 100) as f32;
            self.push(Particle {
                x,
                y: 0.0,
                vx,
                vy,
                color: Color32::WHITE,
                size,
                shape: Shape::Circle,
                life,
                max_life: life,
                is_rain: false,
            });
        }
    }

    /// `add_weather_sunny`.
    pub fn add_weather_sunny(&mut self, rng: &mut Rng, width: f32, count: usize) {
        const COLORS: [&str; 4] = ["#fde68a", "#fcd34d", "#fbbf24", "#fffbeb"];
        for _ in 0..count {
            let x = rng.uniform(0.0, width as f64) as f32;
            let y = rng.uniform(0.0, 100.0) as f32;
            let vx = rng.uniform(-0.5, 0.5) as f32;
            let vy = rng.uniform(-0.5, -0.2) as f32;
            let color = hex(rng.choice(&COLORS));
            let size = rng.uniform(3.0, 7.0) as f32;
            let life = rng.randint(40, 80) as f32;
            self.push(Particle {
                x,
                y,
                vx,
                vy,
                color,
                size,
                shape: Shape::Circle,
                life,
                max_life: life,
                is_rain: false,
            });
        }
    }

    /// `add_fairy_dust`.
    pub fn add_fairy_dust(&mut self, rng: &mut Rng, x: f32, y: f32, count: usize) {
        const COLORS: [&str; 6] = [
            "#c084fc", "#e879f9", "#f0abfc", "#fde68a", "#a5f3fc", "#6ee7b7",
        ];
        for _ in 0..count {
            let ox = rng.uniform(-30.0, 30.0) as f32;
            let oy = rng.uniform(-50.0, 10.0) as f32;
            let vx = rng.uniform(-0.6, 0.6) as f32;
            let vy = rng.uniform(-1.2, -0.3) as f32;
            let color = hex(rng.choice(&COLORS));
            let size = rng.uniform(3.0, 6.0) as f32;
            let life = rng.randint(25, 45) as f32;
            self.push(Particle {
                x: x + ox,
                y: y + oy,
                vx,
                vy,
                color,
                size,
                shape: Shape::Fairy,
                life,
                max_life: life,
                is_rain: false,
            });
        }
    }

    /// `add_magic_trail`.
    pub fn add_magic_trail(&mut self, rng: &mut Rng, x: f32, y: f32) {
        const COLORS: [&str; 4] = ["#c084fc", "#818cf8", "#38bdf8", "#4ade80"];
        let color = hex(rng.choice(&COLORS));
        let size = rng.uniform(4.0, 9.0) as f32;
        let vx = rng.uniform(-0.3, 0.3) as f32;
        let vy = rng.uniform(-0.5, 0.2) as f32;
        let life = rng.randint(8, 18) as f32;
        self.push(Particle {
            x,
            y,
            vx,
            vy,
            color,
            size,
            shape: Shape::MagicDot,
            life,
            max_life: life,
            is_rain: false,
        });
    }

    /// `add_fireworks_burst`.
    pub fn add_fireworks_burst(&mut self, rng: &mut Rng, x: f32, y: f32, count: usize) {
        const SETS: [[&str; 3]; 5] = [
            ["#ffd700", "#ff8c00", "#ff4500"],
            ["#00ff7f", "#00fa9a", "#98fb98"],
            ["#ff69b4", "#ff1493", "#db7093"],
            ["#00bfff", "#87ceeb", "#4169e1"],
            ["#da70d6", "#ee82ee", "#dda0dd"],
        ];
        let chosen = SETS[rng.range_usize(0, SETS.len() - 1)];
        for _ in 0..count {
            let angle = rng.uniform(0.0, std::f64::consts::TAU);
            let speed = rng.uniform(3.0, 9.0);
            let color = hex(rng.choice(&chosen));
            let size = rng.uniform(6.0, 14.0) as f32;
            let life = rng.randint(25, 50) as f32;
            self.push(Particle {
                x,
                y,
                vx: (angle.cos() * speed) as f32,
                vy: (angle.sin() * speed) as f32,
                color,
                size,
                shape: Shape::Firework,
                life,
                max_life: life,
                is_rain: false,
            });
        }
    }

    /// `add_rainbow_ribbon`.
    pub fn add_rainbow_ribbon(&mut self, rng: &mut Rng, x: f32, y: f32, count: usize) {
        const RAINBOW: [&str; 6] = [
            "#ff0000", "#ff7700", "#ffff00", "#00ff00", "#0077ff", "#8800ff",
        ];
        for (i, color) in RAINBOW.iter().enumerate().take(count.max(RAINBOW.len())) {
            let ox = (i as f32 - 3.0) * 10.0;
            let vx = rng.uniform(-0.8, 0.8) as f32;
            let vy = rng.uniform(-2.5, -1.0) as f32;
            let size = rng.uniform(8.0, 14.0) as f32;
            let life = rng.randint(20, 35) as f32;
            self.push(Particle {
                x: x + ox,
                y,
                vx,
                vy,
                color: hex(color),
                size,
                shape: Shape::Ribbon,
                life,
                max_life: life,
                is_rain: false,
            });
        }
    }

    /// `add_lightning_bolt`.
    pub fn add_lightning_bolt(&mut self, rng: &mut Rng, x: f32, y: f32, count: usize) {
        const COLORS: [&str; 4] = ["#fef08a", "#fde047", "#facc15", "#ffffff"];
        for _ in 0..count {
            let ox = rng.uniform(-20.0, 20.0) as f32;
            let oy = rng.uniform(-30.0, 10.0) as f32;
            let vx = rng.uniform(-1.0, 1.0) as f32;
            let vy = rng.uniform(-2.0, -0.5) as f32;
            let color = hex(rng.choice(&COLORS));
            let size = rng.uniform(10.0, 20.0) as f32;
            let life = rng.randint(8, 16) as f32;
            self.push(Particle {
                x: x + ox,
                y: y + oy,
                vx,
                vy,
                color,
                size,
                shape: Shape::Lightning,
                life,
                max_life: life,
                is_rain: false,
            });
        }
    }

    /// `add_teardrops`.
    pub fn add_teardrops(&mut self, rng: &mut Rng, x: f32, y: f32, count: usize) {
        const COLORS: [&str; 4] = ["#93c5fd", "#bfdbfe", "#dbeafe", "#a5f3fc"];
        for _ in 0..count {
            let ox = rng.uniform(-20.0, 20.0) as f32;
            let oy = rng.uniform(-30.0, 10.0) as f32;
            let vx = rng.uniform(-0.4, 0.4) as f32;
            let vy = rng.uniform(2.0, 5.0) as f32;
            let color = hex(rng.choice(&COLORS));
            let size = rng.uniform(5.0, 10.0) as f32;
            let life = rng.randint(25, 45) as f32;
            self.push(Particle {
                x: x + ox,
                y: y + oy,
                vx,
                vy,
                color,
                size,
                shape: Shape::Circle,
                life,
                max_life: life,
                is_rain: true,
            });
        }
    }

    /// `add_magic_circle_sparkles`.
    pub fn add_magic_circle_sparkles(
        &mut self,
        rng: &mut Rng,
        x: f32,
        y: f32,
        radius: f32,
        count: usize,
    ) {
        const COLORS: [&str; 4] = ["#c084fc", "#e879f9", "#818cf8", "#fbbf24"];
        for i in 0..count {
            let angle = (std::f64::consts::TAU / count as f64) * i as f64 + rng.uniform(-0.3, 0.3);
            let px = x + (angle.cos() * radius as f64) as f32;
            let py = y + (angle.sin() * radius as f64) as f32;
            let vx = ((angle + std::f64::consts::FRAC_PI_2).cos() * 1.5) as f32;
            let vy = ((angle + std::f64::consts::FRAC_PI_2).sin() * 1.5) as f32;
            let color = hex(rng.choice(&COLORS));
            let size = rng.uniform(4.0, 9.0) as f32;
            let life = rng.randint(20, 35) as f32;
            self.push(Particle {
                x: px,
                y: py,
                vx,
                vy,
                color,
                size,
                shape: Shape::Fairy,
                life,
                max_life: life,
                is_rain: false,
            });
        }
    }

    /// `ParticleSystem.update`.
    pub fn update(&mut self) {
        for particle in &mut self.particles {
            particle.update();
        }
        self.particles.retain(|particle| particle.life > 0.0);
    }

    /// Draw every live particle at `origin` (the window's top-left in screen space).
    pub fn render(&self, painter: &Painter, origin: Pos2) {
        for particle in &self.particles {
            let center = Pos2::new(origin.x + particle.x, origin.y + particle.y);
            let size = particle.current_size();
            let hs = size / 2.0;
            match particle.shape {
                Shape::Circle | Shape::Fairy | Shape::MagicDot => {
                    painter.circle_filled(center, hs.max(0.5), particle.color);
                }
                Shape::Rectangle => {
                    painter.rect_filled(
                        egui::Rect::from_min_max(
                            Pos2::new(center.x - hs, center.y - hs),
                            Pos2::new(center.x + hs, center.y + hs),
                        ),
                        egui::CornerRadius::ZERO,
                        particle.color,
                    );
                }
                Shape::Heart | Shape::Zzz => {
                    let text = if particle.shape == Shape::Heart {
                        "♥"
                    } else {
                        "Zzz"
                    };
                    painter.text(
                        center,
                        Align2::CENTER_CENTER,
                        text,
                        FontId::proportional(size.max(6.0)),
                        particle.color,
                    );
                }
                Shape::Star | Shape::Firework => {
                    let points = star_points(center, size);
                    painter.add(egui::Shape::convex_polygon(
                        points.to_vec(),
                        particle.color,
                        egui::Stroke::NONE,
                    ));
                }
                Shape::Ribbon => {
                    painter.rect_filled(
                        egui::Rect::from_min_max(
                            Pos2::new(center.x - hs * 2.0, center.y - hs * 0.5),
                            Pos2::new(center.x + hs * 2.0, center.y + hs * 0.5),
                        ),
                        egui::CornerRadius::ZERO,
                        particle.color,
                    );
                }
                Shape::Lightning => {
                    let pts = [
                        Pos2::new(center.x, center.y - size),
                        Pos2::new(center.x + size * 0.4, center.y),
                        Pos2::new(center.x, center.y + size),
                    ];
                    painter.add(egui::Shape::line(
                        pts.to_vec(),
                        egui::Stroke::new(2.0_f32, particle.color),
                    ));
                }
            }
        }
    }
}

fn star_points(center: Pos2, size: f32) -> [Pos2; 8] {
    let hs = size / 2.0;
    [
        Pos2::new(center.x, center.y - size),
        Pos2::new(center.x + hs / 2.0, center.y - hs / 2.0),
        Pos2::new(center.x + size, center.y),
        Pos2::new(center.x + hs / 2.0, center.y + hs / 2.0),
        Pos2::new(center.x, center.y + size),
        Pos2::new(center.x - hs / 2.0, center.y + hs / 2.0),
        Pos2::new(center.x - size, center.y),
        Pos2::new(center.x - hs / 2.0, center.y - hs / 2.0),
    ]
}

fn hex(value: &str) -> Color32 {
    let value = value.trim_start_matches('#');
    if value.len() != 6 {
        return Color32::WHITE;
    }
    let parse =
        |range: std::ops::Range<usize>| u8::from_str_radix(&value[range], 16).unwrap_or(255);
    Color32::from_rgb(parse(0..2), parse(2..4), parse(4..6))
}
