import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

RULES = [{"rule_id": "BR-001", "statement": "申請者は申請を提出できる。", "evidence_ids": ["EV-001"]},
         {"rule_id": "BR-002", "statement": "承認者は申請を承認できる。", "evidence_ids": ["EV-002"]}]
CQS = [{"cq_id": "CQ-001", "related_rules": ["BR-001"]}]
GLOSSARY = [{"term": "申請者", "definition": "申請を提出する役割。", "related_rules": ["BR-001"]}]
QUERIES = [{"query_id": "SQ-001", "cq_id": "CQ-001"}]
REVIEW = {"run_id": "RUN-TEST", "approved_at": None,
          "items": [{"item_id": "RI-001", "rule_id": "BR-001"}]}


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def make_run(tmp_path, *, glossary=GLOSSARY, cqs=CQS, queries=QUERIES, review=REVIEW) -> Path:
    _write(tmp_path / "rules" / "rules.json", RULES)
    if cqs is not None:
        _write(tmp_path / "cqs" / "cqs.json", cqs)
    if glossary is not None:
        _write(tmp_path / "terminology" / "glossary.json", glossary)
    if queries is not None:
        _write(tmp_path / "sparql" / "queries.json", queries)
    if review is not None:
        _write(tmp_path / "review" / "review.json", review)
    return tmp_path


def run_check(run_dir) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "scripts/check_references.py", str(run_dir)],
                          cwd=REPO_ROOT, capture_output=True, text=True)


def test_valid_references_exit_0(tmp_path):
    result = run_check(make_run(tmp_path))
    assert (result.returncode, result.stdout.strip()) == (0, "OK")


def test_unknown_glossary_rule_reference_exits_1(tmp_path):
    bad = [{"term": "承認者", "definition": "承認する役割。", "related_rules": ["BR-999"]}]
    result = run_check(make_run(tmp_path, glossary=bad))
    assert result.returncode == 1 and "BR-999" in result.stderr


def test_unknown_cq_reference_exits_1(tmp_path):
    result = run_check(make_run(tmp_path, cqs=[{"cq_id": "CQ-001", "related_rules": ["BR-999"]}]))
    assert result.returncode == 1 and "BR-999" in result.stderr


def test_orphan_query_cq_exits_1(tmp_path):
    result = run_check(make_run(tmp_path, queries=[{"query_id": "SQ-001", "cq_id": "CQ-999"}]))
    assert result.returncode == 1 and "CQ-999" in result.stderr


def test_unknown_review_rule_exits_1(tmp_path):
    bad = {"run_id": "R", "items": [{"item_id": "RI-001", "rule_id": "BR-999"}]}
    result = run_check(make_run(tmp_path, review=bad))
    assert result.returncode == 1 and "BR-999" in result.stderr


def test_missing_rules_exits_1(tmp_path):
    result = run_check(tmp_path)
    assert result.returncode == 1 and "FAILED" in result.stdout


def test_wrong_argc_exits_2():
    result = subprocess.run([sys.executable, "scripts/check_references.py"],
                            cwd=REPO_ROOT, capture_output=True, text=True)
    assert result.returncode == 2 and "usage" in result.stderr
