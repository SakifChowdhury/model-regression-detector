import json
from pathlib import Path

ROOT = Path(__file__).parent.parent


def write_settings(folder: Path, **changes) -> Path:
    """Settings that use the real prompts but keep everything else in a test folder."""
    values = {
        "prompts": str(ROOT / "prompts"),
        "dataset": "golden.json",
        "runs": "runs",
        "answers": "answers.json",
        "model": "fake",
        "judge": "none",
        "timeout_s": 5,
        "baseline_prompt": "v1",
        "baseline_model": "fake",
        "warn_drop": 3,
        "critical_drop": 8,
        "drift_runs": 7,
        "drift_limit": 80,
    }
    path = folder / "regress.yaml"
    path.write_text(json.dumps(values | changes), encoding="utf-8")  # JSON is also valid YAML
    return path
