import json
import subprocess
import sys

import pytest
from jsonschema import ValidationError

from state.manifest import load_manifest, new_manifest, save_manifest
from state.record_state import record


def _run(tmp_path):
    run_dir = tmp_path / "RUN-TEST"
    run_dir.mkdir()
    save_manifest(run_dir / "manifest.json", new_manifest("RUN-TEST"))
    return run_dir


def test_records_status_and_stage(tmp_path):
    run_dir = _run(tmp_path)
    record(run_dir, "VALIDATING", "validate")
    manifest = load_manifest(run_dir / "manifest.json")
    assert manifest["status"] == "VALIDATING"
    assert manifest["current_stage"] == "validate"


def test_backup_holds_previous_manifest(tmp_path):
    run_dir = _run(tmp_path)
    record(run_dir, "VALIDATING", "validate")
    backup = json.loads((run_dir / "logs" / "manifest-pre-VALIDATING.json").read_text(encoding="utf-8"))
    assert backup["status"] == "INGESTING"


def test_invalid_status_leaves_manifest_untouched(tmp_path):
    run_dir = _run(tmp_path)
    with pytest.raises(ValidationError):
        record(run_dir, "NOT_A_STATE", "validate")
    assert load_manifest(run_dir / "manifest.json")["status"] == "INGESTING"


def test_records_any_status_without_machine_gating(tmp_path):
    run_dir = _run(tmp_path)
    record(run_dir, "COMPLETED", "report")
    assert load_manifest(run_dir / "manifest.json")["status"] == "COMPLETED"


def test_freeze_records_ontology_freeze(tmp_path):
    run_dir = _run(tmp_path)
    record(run_dir, "GENERATING_SPARQL", "generate_sparql", freeze=True)
    assert "frozen_at" in load_manifest(run_dir / "manifest.json")["ontology_freeze"]


def test_cli_emits_updated_manifest(tmp_path):
    run_dir = _run(tmp_path)
    proc = subprocess.run([sys.executable, "scripts/state/record_state.py",
                           str(run_dir), "VALIDATING", "validate"],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["status"] == "VALIDATING"


def test_cli_freeze_flag(tmp_path):
    run_dir = _run(tmp_path)
    proc = subprocess.run([sys.executable, "scripts/state/record_state.py",
                           str(run_dir), "GENERATING_SPARQL", "generate_sparql", "--freeze"],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert "ontology_freeze" in json.loads(proc.stdout)