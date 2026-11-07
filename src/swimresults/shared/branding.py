from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class ThemePreset:
    key: str
    label: str
    paper: str
    raised: str
    surface: str
    rule: str
    strong_rule: str
    accent: str
    soft: str

    def css_variables(self) -> str:
        colors = {"paper": self.paper, "paper-raised": self.raised, "paper-2": self.surface,
                  "rule": self.rule, "rule-strong": self.strong_rule, "accent": self.accent,
                  "accent-soft": self.soft, "ink": "#16140f", "ink-2": "#3d3a32",
                  "ink-3": "#6b675c", "ink-4": "#9a9588"}
        return "".join(f"--{key}:{value};" for key, value in colors.items())


THEMES = (
    ThemePreset("warm", "Warm paper", "#faf8f4", "#fffdfa", "#f3efe7", "#e3ddd0", "#c8c0ad", "#b54323", "#f7e8e0"),
    ThemePreset("ocean", "Ocean", "#f5f8fb", "#fcfdff", "#eaf0f7", "#d7e1ec", "#acbfd2", "#245c86", "#dcebf6"),
    ThemePreset("forest", "Forest", "#f6f8f3", "#fcfdf9", "#edf1e7", "#dce3d2", "#b3c2a4", "#3e653d", "#dfeada"),
    ThemePreset("plum", "Plum", "#f9f6fa", "#fefcff", "#f0eaf3", "#e1d7e6", "#c2aecb", "#754582", "#f0e5f4"),
    ThemePreset("slate", "Slate", "#f6f7f8", "#fcfdfe", "#eceff2", "#dce0e5", "#b4bec8", "#465c71", "#e0e8ef"),
)


def theme_preset(key: str) -> ThemePreset:
    for theme in THEMES:
        if theme.key == key:
            return theme
    raise ValueError("Choose an available theme.")


def theme_choices() -> list[dict[str, str]]:
    return [{"key": theme.key, "label": theme.label, "css": theme.css_variables()} for theme in THEMES]


@dataclass(frozen=True)
class ClubBranding:
    display_name: str
    short_name: str
    theme_key: str = "warm"
    revision: int = 0
    has_logo: bool = False

    @classmethod
    def from_row(cls, club: Mapping[str, Any], row: Mapping[str, Any] | None = None) -> "ClubBranding":
        row = row or {}
        return cls(str(club["display_name"]), str(row.get("short_name") or club["slug"].upper()),
                   str(row.get("theme_key") or "warm"), int(row.get("revision") or 0), bool(row.get("logo_data")))

    def css_variables(self) -> str:
        return theme_preset(self.theme_key).css_variables()
