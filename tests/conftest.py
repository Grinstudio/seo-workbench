import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = Path(__file__).resolve().parent / "golden"


def load_make_sample():
    spec = importlib.util.spec_from_file_location(
        "make_sample", ROOT / "examples" / "make_sample.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["make_sample"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def sample_root(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("sample")
    load_make_sample().write_sample(out)
    return out
