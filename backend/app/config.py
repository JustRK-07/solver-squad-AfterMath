"""Settings, read from the environment once per app instance."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _flag(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes"}


@dataclass(frozen=True)
class Settings:
    db_path: str = "aftermath.db"
    seed_path: Path = REPO_ROOT / "data" / "aftermath-seed.json"
    # Pins "today" so the June 2026 sample data keeps its meaning. Empty = real date.
    fixed_today: date | None = None
    allow_reset: bool = False
    cors_origins: list[str] = field(default_factory=lambda: ["http://localhost:3000"])
    openai_api_key: str = ""
    openai_model: str = "gpt-4o"
    openai_base_url: str = "https://api.openai.com/v1"
    hindsight_base_url: str = ""
    hindsight_api_key: str = ""
    hindsight_bank_id: str = ""

    @classmethod
    def from_env(cls) -> Settings:
        pinned = os.getenv("AFTERMATH_TODAY", "").strip()
        return cls(
            db_path=os.getenv("AFTERMATH_DB", "aftermath.db"),
            seed_path=Path(os.getenv("AFTERMATH_SEED", str(cls.seed_path))),
            fixed_today=date.fromisoformat(pinned) if pinned else None,
            allow_reset=_flag("AFTERMATH_ALLOW_RESET"),
            cors_origins=[
                o.strip()
                for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
                if o.strip()
            ],
            openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4o"),
            openai_base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
            hindsight_base_url=os.getenv("HINDSIGHT_BASE_URL", "").strip(),
            hindsight_api_key=os.getenv("HINDSIGHT_API_KEY", "").strip(),
            hindsight_bank_id=os.getenv("HINDSIGHT_BANK_ID", "").strip(),
        )

    def today(self) -> date:
        return self.fixed_today or date.today()
