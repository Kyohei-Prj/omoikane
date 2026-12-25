import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from validate_artifact import collect_errors

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = Path(__file__).parent / "fixtures"


def load_fixture(name):
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def load_schema(name):
    return json.loads((REPO_ROOT / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8"))


def rule_without_statement():
    rule = copy.deepcopy(load_fixture("rule.json"))
    del rule["statement"]
    return rule


def rule_with_bad_confidence():
    rule = copy.deepcopy(load_fixture("rule.json"))
    rule["confidence"] = 1.5
    return rule


def test_valid_array_of_rules_passes():
    assert collect_errors([load_fixture("rule.json")], load_schema("rule")) == []


def test_array_with_invalid_item_fails():
    assert collect_errors([load_fixture("rule.json"), rule_without_statement()], load_schema("rule"))


def test_out_of_range_confidence_fails():
    assert collect_errors([rule_with_bad_confidence()], load_schema("rule"))


def test_valid_object_passes():
    assert collect_errors(load_fixture("rule.json"), load_schema("rule")) == []
    assert collect_errors(load_fixture("document.json"), load_schema("document")) == []


def test_invalid_object_fails():
    assert collect_errors({}, load_schema("rule"))


def run_cli(instance_path):
    command = [sys.executable, "scripts/validate_artifact.py", "schemas/rule.schema.json", str(instance_path)]
    return subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True)


@pytest.mark.parametrize(
    ("instance", "expected_exit"),
    [([load_fixture("rule.json")], 0), ([rule_without_statement()], 1)],
)
def test_cli_exit_codes(tmp_path, instance, expected_exit):
    instance_path = tmp_path / "instance.json"
    instance_path.write_text(json.dumps(instance, ensure_ascii=False), encoding="utf-8")
    result = run_cli(instance_path)
    assert (result.returncode, "OK" in result.stdout) == (expected_exit, expected_exit == 0)