import json
from pathlib import Path

ROOT = Path(__file__).parent.parent


def write_settings(folder: Path, **changes) -> Path:
    """Settings that use the real prompts but keep everything else in a test folder."""
    values = {
        "prompts": str(ROOT / "prompts"),
        "dataset": "golden.json",
        "runs": "runs",
        "model": "fake",
        "judge": "none",
        "timeout_s": 5,
    }
    path = folder / "regress.yaml"
    path.write_text(json.dumps(values | changes), encoding="utf-8")  # JSON is also valid YAML
    return path
