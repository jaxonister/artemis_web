"""项目路径解析。"""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_TRACES_DIR = PROJECT_ROOT / "traces"
DEFAULT_LOG_DIR = PROJECT_ROOT / "logs"
DEFAULT_FILTERS_DIR = PROJECT_ROOT / "filters"
DEFAULT_DOWNLOAD_DIR = PROJECT_ROOT / "downloads"
