import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

AXIOMS = [
    {"axiom_id": "AX-0001", "axiom_type": "Declaration", "subject": "ex:Applicant",
     "predicate": "rdf:type", "object": "owl:Class", "derived_from": ["BR-001"],
     "evidence": [{"evidence_id": "EV-001", "kind": "BUSINESS_EVIDENCE", "citation": "c"}],
     "generation": {"agent": "ontology-engineer", "run_id": "RUN-TEST"}},
    {"axiom_id": "AX-0002", "axiom_type": "Declaration", "subject": "ex:Approver",
     "predicate": "rdf:type", "object": "owl:Class", "derived_from": [],
     "evidence": [{"evidence_id": "EV-101", "kind": "ONTOLOGY_DESIGN", "citation": "c"}],
     "generation": {"agent": "ontology-engineer", "run_id": "RUN-TEST"}},
]
NEW_AXIOM = {"axiom_id": "AX-0003", "axiom_type": "Declaration", "subject": "ex:Application",
             "predicate": "rdf:type", "object": "owl:Class", "derived_from": ["BR-001"],
             "evidence": [{"evidence_id": "EV-201", "kind": "BUSINESS_EVIDENCE", "citation": "c"}],
             "generation": {"agent": "ontology-engineer", "run_id": "RUN-TEST"}}
TTL = "@prefix ex: <https://example.org/o/> .\nex:Applicant a <http://www.w3.org/2002/07/owl#Class> .\n"


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False),
                    encoding="utf-8")


def make_run_dir(root: Path) -> Path:
    _write(root / "ontology" / "assertions.json", AXIOMS)
    _write(root / "ontology" / "ontology.ttl", TTL)
    return root


def run_apply(run_dir: Path, patch: dict) -> subprocess.CompletedProcess:
    patch_path = run_dir.parent / "patch.json"
    _write(patch_path, patch)
    return subprocess.run([sys.executable, "scripts/apply_repair.py", str(run_dir), str(patch_path)],
                          cwd=REPO_ROOT, capture_output=True, text=True)


def _read_assertions(run_dir: Path) -> list:
    return json.loads((run_dir / "ontology" / "assertions.json").read_text(encoding="utf-8"))


def _snapshot(run_dir: Path) -> tuple:
    return ((run_dir / "ontology" / "assertions.json").read_bytes(),
            (run_dir / "ontology" / "ontology.ttl").read_bytes())


def test_upsert_replaces_existing_axiom_in_place(tmp_path):
    run_dir = make_run_dir(tmp_path / "run")
    changed = {**AXIOMS[0], "subject": "ex:ApplicantRole"}
    result = run_apply(run_dir, {"upsert_axioms": [changed]})
    assert (result.returncode, result.stdout.strip()) == (0, "OK upserted=1 removed=0")
    assert _read_assertions(run_dir) == [changed, AXIOMS[1]]


def test_upsert_appends_new_axiom(tmp_path):
    run_dir = make_run_dir(tmp_path / "run")
    result = run_apply(run_dir, {"upsert_axioms": [NEW_AXIOM]})
    assert (result.returncode, result.stdout.strip()) == (0, "OK upserted=1 removed=0")
    assert _read_assertions(run_dir) == [*AXIOMS, NEW_AXIOM]


def test_removal_deletes_axiom(tmp_path):
    run_dir = make_run_dir(tmp_path / "run")
    result = run_apply(run_dir, {"remove_axiom_ids": ["AX-0001"]})
    assert (result.returncode, result.stdout.strip()) == (0, "OK upserted=0 removed=1")
    assert _read_assertions(run_dir) == [AXIOMS[1]]


def test_ttl_present_replaces_file(tmp_path):
    run_dir = make_run_dir(tmp_path / "run")
    result = run_apply(run_dir, {"ttl": TTL + "# repaired\n"})
    assert (result.returncode, result.stdout.strip()) == (0, "OK upserted=0 removed=0")
    assert (run_dir / "ontology" / "ontology.ttl").read_text(encoding="utf-8") == TTL + "# repaired\n"


def test_ttl_absent_leaves_file_byte_identical(tmp_path):
    run_dir = make_run_dir(tmp_path / "run")
    before = (run_dir / "ontology" / "ontology.ttl").read_bytes()
    result = run_apply(run_dir, {"upsert_axioms": [NEW_AXIOM]})
    assert result.returncode == 0
    assert (run_dir / "ontology" / "ontology.ttl").read_bytes() == before


def test_unknown_remove_id_fails_and_writes_nothing(tmp_path):
    run_dir = make_run_dir(tmp_path / "run")
    before = _snapshot(run_dir)
    result = run_apply(run_dir, {"remove_axiom_ids": ["AX-9999"]})
    assert result.returncode == 1 and result.stdout.strip() == "FAILED" and "AX-9999" in result.stderr
    assert _snapshot(run_dir) == before


def test_schema_invalid_upsert_fails_and_writes_nothing(tmp_path):
    run_dir = make_run_dir(tmp_path / "run")
    before = _snapshot(run_dir)
    result = run_apply(run_dir, {"upsert_axioms": [{"axiom_id": "AX-0003"}]})
    assert result.returncode == 1 and "FAILED" in result.stdout and "assertions[2]" in result.stderr
    assert _snapshot(run_dir) == before
