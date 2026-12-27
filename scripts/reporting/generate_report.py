import json
import sys
from pathlib import Path

_USAGE = "usage: uv run python scripts/reporting/generate_report.py <run_dir>"
_REQUIRED = {"manifest": ("manifest.json",), "rules": ("rules", "rules.json"),
             "assertions": ("ontology", "assertions.json")}
_OPTIONAL = {"cqs": ("cqs", "cqs.json"), "glossary": ("terminology", "glossary.json"),
             "sparql": ("sparql", "queries.json"),
             "validation": ("validation", "final", "validation.json"),
             "review": ("review", "review.json"),
             "fidelity": ("fidelity", "fidelity.json")}


def _load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_required(root: Path) -> dict:
    return {key: _load_json(root.joinpath(*parts)) for key, parts in _REQUIRED.items()}


def _load_maybe(path: Path) -> object:
    return _load_json(path) if path.exists() else None


def _load_optional(root: Path) -> dict:
    return {key: _load_maybe(root.joinpath(*parts)) for key, parts in _OPTIONAL.items()}


def _load_run(run_dir: str) -> tuple:
    root = Path(run_dir)
    return _load_required(root), _load_optional(root)


def _cell(text: object) -> str:
    return str(text).replace("|", "\\|")


def _excerpt(text: str, limit: int = 40) -> str:
    return text if len(text) <= limit else text[:limit] + "…"


def _passed_line(name: str, data) -> str:
    if data is None:
        return f"- {name}: なし"
    return f"- {name}.passed: {data['passed']}"


def _counts_line(run: dict, optional: dict) -> str:
    counts = {"rules": len(run["rules"]), "axioms": len(run["assertions"])}
    counts.update({key: len(optional[key] or []) for key in ("cqs", "glossary", "sparql")})
    return "- counts: " + " / ".join(f"{key} {value}" for key, value in counts.items())


def _review_line(optional: dict) -> str:
    review = optional["review"]
    if review is None:
        return "- review: なし"
    items = review.get("items", [])
    needs = sum(1 for item in items if item.get("status") == "NEEDS_REVIEW")
    return f"- review: items {len(items)} / needs_review {needs}"


def _owl_consistency_line(validation) -> str:
    results = validation.get("results", []) if validation else []
    if any(result["validator"] == "OWL_CONSISTENCY" for result in results):
        return ""
    return "- owl_consistency: 未検査（Reasoner 未導入。設計書 §8 の拡張ポイント）"


def _summary_lines(run: dict, optional: dict) -> list[str]:
    manifest = run["manifest"]
    return [f"- run_id: {manifest['run_id']}", f"- status: {manifest['status']}",
            f"- attempts: {manifest['retry']['attempts']} / {manifest['retry']['max_attempts']}",
            _passed_line("validation", optional["validation"]),
            _passed_line("fidelity", optional["fidelity"]), _counts_line(run, optional),
            _review_line(optional), _owl_consistency_line(optional["validation"])]


def _axiom_ids_for(rule_id: str, assertions: list) -> list[str]:
    return [axiom["axiom_id"] for axiom in assertions if rule_id in axiom.get("derived_from", [])]


def _rule_row(rule: dict, assertions: list) -> str:
    ids = _axiom_ids_for(rule["rule_id"], assertions)
    return f"| {_cell(rule['rule_id'])} | {_cell(rule['statement'])} | {', '.join(ids) or 'なし'} |"


def _rule_axiom_table(rules: list, assertions: list) -> list[str]:
    header = ["| rule_id | statement | derived axioms |", "| --- | --- | --- |"]
    return header + [_rule_row(rule, assertions) for rule in rules]


def _evidence_text(axiom: dict) -> str:
    parts = [f"{e['evidence_id']} ({e['kind']}): {_excerpt(e['citation'])}"
             for e in axiom.get("evidence", [])]
    return "; ".join(parts) or "なし"


def _axiom_triple(axiom: dict) -> str:
    if {"subject", "predicate", "object"} <= axiom.keys():
        return f"{axiom['subject']} {axiom['predicate']} {axiom['object']}"
    # expression 公理（基数・CustomRule）は三重項を持たないため axiom_type を表示する。
    return f"[{axiom['axiom_type']}: expression]"


def _axiom_row(axiom: dict) -> str:
    return f"| {axiom['axiom_id']} | {_cell(_axiom_triple(axiom))} | {_cell(_evidence_text(axiom))} |"


def _axiom_evidence_table(assertions: list) -> list[str]:
    header = ["| axiom_id | axiom | evidence |", "| --- | --- | --- |"]
    return header + [_axiom_row(axiom) for axiom in assertions]


def _result_line(result: dict) -> str:
    target = result.get("target_id") or "-"
    failure = f" ({result['failure_type']})" if result.get("failure_type") else ""
    return f"  - [{result['validator']}] {target}: {result['status']}{failure}"


def _validation_lines(validation) -> list[str]:
    if validation is None:
        return ["- validation: なし"]
    results = validation.get("results", [])
    lines = [f"- validation: passed={validation['passed']}, results {len(results)}"]
    return lines + [_result_line(result) for result in results]


def _fidelity_lines(fidelity) -> list[str]:
    if fidelity is None:
        return ["- fidelity: なし"]
    lines = [f"- fidelity: passed={fidelity['passed']}"]
    return lines + [f"  - [{finding['kind']}] {_cell(finding['detail'])}"
                    for finding in fidelity.get("findings", [])]


def _findings_lines(optional: dict) -> list[str]:
    return _validation_lines(optional["validation"]) + _fidelity_lines(optional["fidelity"])


def _section(title: str, lines: list[str]) -> list[str]:
    return ["", f"## {title}", ""] + lines


def _build_report(run: dict, optional: dict) -> str:
    blocks = [[f"# Pipeline Report: {run['manifest']['run_id']}"], _summary_lines(run, optional),
              _section("ルール↔公理対応表", _rule_axiom_table(run["rules"], run["assertions"])),
              _section("公理↔根拠対応表", _axiom_evidence_table(run["assertions"])),
              _section("検証・監査所見", _findings_lines(optional))]
    return "\n".join(line for block in blocks for line in block) + "\n"


def _write_report(run_dir: str, text: str) -> None:
    report_dir = Path(run_dir).joinpath("report")
    report_dir.mkdir(parents=True, exist_ok=True)
    report_dir.joinpath("report.md").write_text(text, encoding="utf-8")


def _generate(run_dir: str) -> tuple[bool, str]:
    try:
        _write_report(run_dir, _build_report(*_load_run(run_dir)))
        return True, ""
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return False, f"{run_dir}: {exc}"


def _report(ok: bool, error: str) -> int:
    if not ok:
        print(error, file=sys.stderr)
    print("OK" if ok else "FAILED")
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(_USAGE, file=sys.stderr)
        return 2
    return _report(*_generate(argv[1]))


if __name__ == "__main__":
    sys.exit(main(sys.argv))