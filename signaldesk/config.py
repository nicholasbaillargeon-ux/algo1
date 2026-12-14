"""Runtime configuration, read from the environment (and an optional .env next to the project)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    lake_dir: Path = Path(os.environ.get("SD_LAKE_DIR", str(Path.home() / "market-lab/data/lake")))
    data_dir: Path = Path(os.environ.get("SD_DATA_DIR", str(ROOT / "data")))
    llm_base_url: str = os.environ.get("SD_LLM_BASE_URL", "https://litellm.baillargeon.casa/v1").rstrip("/")
    llm_api_key: str = os.environ.get("SD_LLM_API_KEY", "")
    llm_model: str = os.environ.get("SD_LLM_MODEL", "openrouter/deepseek/deepseek-v4-flash")
    llm_fallback: str = os.environ.get("SD_LLM_FALLBACK", "qwen3.8-27b")
    llm_timeout: float = float(os.environ.get("SD_LLM_TIMEOUT", "90"))
    host: str = os.environ.get("SD_HOST", "0.0.0.0")
    port: int = int(os.environ.get("SD_PORT", "8140"))


settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)

# Cross-asset ETF universe (ML4T's ETF case study is the template: liquid, multi-asset, daily).
UNIVERSE: dict[str, str] = {
    "SPY": "US Equity", "QQQ": "US Equity", "IWM": "US Equity",
    "MTUM": "Factor", "VLUE": "Factor", "QUAL": "Factor", "USMV": "Factor",
    "EFA": "Intl Equity", "EEM": "Intl Equity", "VGK": "Intl Equity", "EWJ": "Intl Equity",
    # single-country funds; all start 2015 in the lake, all trade >$40M/day
    "EWG": "Intl Equity", "EWU": "Intl Equity", "EWC": "Intl Equity", "EWA": "Intl Equity",
    "EWH": "Intl Equity", "EWY": "Intl Equity", "EWT": "Intl Equity", "FXI": "Intl Equity",
    "INDA": "Intl Equity", "EWZ": "Intl Equity",
    "XLK": "Sector", "XLF": "Sector", "XLE": "Sector", "XLV": "Sector", "XLU": "Sector",
    "XLP": "Sector", "XLI": "Sector", "XLY": "Sector", "XLB": "Sector",
    "TLT": "Rates", "IEF": "Rates", "SHY": "Rates", "TIP": "Rates",
    "LQD": "Credit",
    "GLD": "Commodity", "SLV": "Commodity", "DBC": "Commodity", "USO": "Commodity",
    "VNQ": "Real Estate",
}
