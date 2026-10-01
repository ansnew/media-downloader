//! Right-click menu actions — a port of `anika/app/menu_actions.py`.

/// `(action_key, label)`.
pub const PET_TOOL_ACTIONS: &[(&str, &str)] = &[
    ("spellbook", "Today"),
    ("timer", "Workday"),
    ("magic_clean", "Free memory"),
];

/// `(action_key, label)`.
pub const PET_FORCE_ACTIONS: &[(&str, &str)] = &[
    ("action", "Cast a spell"),
    ("sleeping", "Sleep"),
    ("dance", "Dance"),
    ("waving", "Wave"),
    ("crying", "Cry"),
    ("eating", "Eat"),
    ("study", "Study"),
    ("tea", "Drink tea"),
    ("broom", "Broom flight"),
    ("blush", "Blush"),
    ("laugh", "Laugh"),
    ("shocked", "Shocked"),
    ("peek", "Peek"),
    ("focus", "Focus"),
    ("chase", "Chase mouse"),
    ("hide", "Hide"),
];

/// `PET_QUIT_ACTION`.
pub const PET_QUIT_ACTION: (&str, &str) = ("quit", "Quit Anika");
