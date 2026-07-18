"""
Regression test for WP-20: on Windows, sys.stdout.encoding defaults to the
legacy system codepage (e.g. cp1252), not UTF-8. Every scripts/*.py CLI
sidecar that prints json.dumps(..., ensure_ascii=False) mangled non-ASCII
output on its way to stdout until it reconfigured stdout to UTF-8 at import
time. Found live in scripts/sourceclaw.py against the real ANVISA RSS feed;
this test asserts every other sidecar entry point carries the same fix.
"""
import importlib
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

# Every scripts/*.py that prints json.dumps(...) and must reconfigure stdout.
MODULES = [
    "sourceclaw",
    "picoclaw",
    "bibmatrix",
    "minirag",
    "vja_client",
    "vja_stub",
    "dora_gateway",
    "dora_worker",
    "dora_http_smoke",
    "gogcli",
    "gogcli_client",
    "dpdispatcher_stub",
    "tuneclaw",
    "sciclaw",
    "perf_baseline",
    "support_bundle",
    "evalclaw",
    "doctor",
]


@pytest.mark.parametrize("module_name", MODULES)
def test_module_reconfigures_stdout_to_utf8(module_name):
    importlib.import_module(module_name)
    assert sys.stdout.encoding is not None
    assert sys.stdout.encoding.lower().replace("-", "") == "utf8"


def test_non_ascii_json_round_trips_through_stdout(capsys):
    text = json.dumps({"msg": "Notificação de apreensão: ção, ã, í, ç"}, ensure_ascii=False)
    print(text)
    captured = capsys.readouterr()
    assert "Notificação de apreensão" in captured.out
    assert "\\u" not in captured.out
