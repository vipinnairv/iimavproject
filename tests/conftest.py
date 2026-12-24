"""Source files stay off git. Set BVA_GOLDEN_DIR to their folder, or keep them in tests/golden/."""
import os
from pathlib import Path

import pandas as pd
import pytest

from core.classify.lines import classify_lines
from core.config.loader import SEED, load_config
from core.config.schema import Decision
from core.ingest.erpnext_gl import read_gl

GOLDEN = Path(os.environ.get("BVA_GOLDEN_DIR", Path(__file__).parent / "golden"))
HERE = any(GOLDEN.glob("*.xlsx")) and (SEED / "fund_lines.yaml").exists()


@pytest.fixture(scope="session")
def golden():
    """Config, and the Nov 2026 lines once the suggestion of every unclear entry is accepted."""
    if not HERE:
        pytest.skip("source files or built config not here")
    from scripts.seed_from_workbook import golden_files
    config = load_config()
    gl = pd.concat([read_gl(p) for p in golden_files(GOLDEN)[1].values()], ignore_index=True)
    first = classify_lines(gl, config)
    asked = first[first["status"] == "check"]
    picks = [Decision(key=r.key, action=r.hint_action, project=r.hint_project, head_code=r.hint_head, reason="Suggestion",
                      decided_by="test", decided_at="2026-12-24T00:00:00") for r in asked.itertuples()]
    return config, first, classify_lines(gl, config, picks)
