"""忠実性監査 findings のトリアージ：kind→修復担当の決定論的な表で修復指示（failures.json）を生成する。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate_artifact import collect_errors, local_registry

_USAGE = "usage: uv run python scripts/triage_fidelity.py <run_dir> <NN>"
_REPO_ROOT = Path(__file__).resolve().parents[1]
_FIDELITY_SCHEMA_PATH = _REPO_ROOT / "schemas" / "fidelity.schema.json"
_FAILURE_SCHEMA_PATH = _REPO_ROOT / "schemas" / "failure.schema.json"

# kind → 修復担当。表にない kind は human 路由（Orchestrator が NEEDS_REVIEW へescalate する）。
_ROUTING = {
    "missing_rule": "ontology-engineer",
    "missing_exception": "ontology-engineer",
    "coverage_gap": "ontology-engineer",
    "semantic_weakening": "ontology-engineer",
    "unsupported_axiom": "ontology-engineer",
    "over_generalization": "ontology-engineer",
    "semantic_strengthening": "ontology-engineer",
    "unsupported_assumption": "ontology-engineer",
    "contradiction": "ontology-engineer",
    "evidence_gap": "orchestrator",
}

_INSTRUCTIONS = {
    "missing_rule": "承認済みルールに対応する公理を追加する。ルール起因と判明した場合は修復せず報告する",
    "missing_exception": "欠落している例外条件を公理レベル（disjointness・制限・否定）で表現する",
    "coverage_gap": "欠落している意味要素を表現する公理を追加する",
    "semantic_weakening": "公理から脱落した必須条件を恢復する",
    "unsupported_axiom": "根拠を確認できない公理を削除または弱化する",
    "over_generalization": "公理の適用範囲をルール・原文が主張する範囲へ狭める",
    "semantic_strengthening": "原文にない制約を削除または弱化する",
    "unsupported_assumption": "暗黙の推論を事実として表現している記述を削除または条件化する",
    "contradiction": "矛盾する公理（またはルールと公理）を最小パッチで解消する",
    "evidence_gap": "check_provenance.py で切り分け、該当側の evidence 引用を最小修正する",
}

_INVARIANTS = [
    "対象外の公理・ルール・CQ のIDと意味を維持する",
    "Evidence と derived_from の対応を維持する",
    "成果物全体の再生成はしない（patch 単位のみ）",
]

_REGRESSION_TESTS = [
    "構造検証の再実行（parse_turtle / check_provenance / validate_shacl / execute_sparql）",
    "同一 finding の再監査（fresh context）",
]


def _load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _schema_errors(instance: object, schema_path: Path) -> list[str]:
    schema = _load_json(schema_path)
    return collect_errors(instance, schema, local_registry(str(schema_path)))


def _root_cause_of(finding: dict) -> dict:
    return {"category": "ONTOLOGY_ISSUE", "confidence": 1.0,
            "reason": f"finding kind ({finding['kind']}) による決定論的ルーティング"}


def _repair_of(finding: dict) -> dict:
    affected = finding["affected_artifact"]
    kind = finding["kind"]
    return {"agent": _ROUTING.get(kind, "human"), "scope": "ENTITY",
            "target": affected["id"], "change_type": "PATCH",
            "instruction": _INSTRUCTIONS.get(kind, "kind が路由表にないため人間裁定が必要。自動修復しない"),
            "invariants": _INVARIANTS}


def _failure_of(finding: dict) -> dict:
    return {"failure_id": finding["finding_id"], "failure_type": "FIDELITY_VIOLATION",
            "root_cause": _root_cause_of(finding),
            "affected_artifact": finding["affected_artifact"],
            "evidence": [finding["detail"]],
            "repair": _repair_of(finding),
            "regression_tests": _REGRESSION_TESTS}


def _write_failures(run_dir: Path, iteration: str, failures: list) -> Path:
    path = run_dir / "fidelity" / f"repair-{iteration}" / "failures.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"failures": failures}, ensure_ascii=False, indent=2) + "\n"
    path.write_text(text, encoding="utf-8")
    return path


def _summarize(failures: list) -> str:
    routed = ", ".join(f"{f['failure_id']}→{f['repair']['agent']}" for f in failures)
    return f"findings={len(failures)} {routed}"


def _run(run_dir: Path, iteration: str) -> int:
    fidelity_path = run_dir / "fidelity" / "fidelity.json"
    try:
        fidelity = _load_json(fidelity_path)
    except (OSError, ValueError) as exc:
        print(f"cannot read {fidelity_path}: {exc}", file=sys.stderr)
        print("FAILED")
        return 1
    errors = _schema_errors(fidelity, _FIDELITY_SCHEMA_PATH)
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        print("FAILED")
        return 1
    failures = [_failure_of(finding) for finding in fidelity["findings"]]
    errors = _schema_errors(failures, _FAILURE_SCHEMA_PATH)
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        print("FAILED")
        return 1
    _write_failures(run_dir, iteration, failures)
    print(_summarize(failures))
    print("OK")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(_USAGE, file=sys.stderr)
        return 2
    return _run(Path(argv[1]), argv[2])


if __name__ == "__main__":
    sys.exit(main(sys.argv))