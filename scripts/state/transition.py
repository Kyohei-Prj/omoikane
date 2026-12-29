import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from state.manifest import load_manifest, new_manifest, save_manifest
from state.state_machine import RunMachine

_USAGE = ("usage: uv run python scripts/state/transition.py <verb> <run_dir> [args] "
          "verbs: init|stage_complete|approve|validation_failed|design_failed|audit_failed|"
          "repair_complete|needs_review|fail|record-artifact|show")


def _manifest_path(run_dir: Path) -> Path:
    return run_dir / "manifest.json"


def _emit(manifest: dict) -> None:
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


def _backup(run_dir: Path, verb: str) -> None:
    path = _manifest_path(run_dir)
    if not path.is_file():
        raise FileNotFoundError(f"manifest not found: {path}")
    logs = run_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, logs / f"manifest-pre-{verb}.json")


def _load(run_dir: Path) -> dict:
    return load_manifest(_manifest_path(run_dir))


def _init(run_dir: Path) -> dict:
    path = _manifest_path(run_dir)
    if path.is_file():
        return _load(run_dir)
    manifest = new_manifest(run_dir.name)
    save_manifest(path, manifest)
    return manifest


def _save(machine: RunMachine, run_dir: Path) -> dict:
    machine.save(_manifest_path(run_dir))
    return machine.manifest


def _apply_fail(machine: RunMachine, args: list) -> dict:
    if args:
        machine.manifest["last_error"] = " ".join(args)
    machine.fail_unrecoverable()
    return machine.manifest


def _apply_id(machine: RunMachine, verb: str, args: list) -> dict:
    value = args[0] if len(args) == 1 else None
    if len(args) > 1:
        raise ValueError(_USAGE)
    getattr(machine, verb)(value)
    return machine.manifest


def _apply_simple(machine: RunMachine, verb: str) -> dict:
    actions = {"stage_complete": machine.stage_complete, "approve": machine.approve,
               "repair_complete": machine.repair_complete,
               "needs_review": machine.request_review}
    if verb not in actions:
        raise ValueError(_USAGE)
    actions[verb]()
    return machine.manifest


def _apply(machine: RunMachine, verb: str, args: list) -> dict:
    if verb == "fail":
        return _apply_fail(machine, args)
    if verb in ("validation_failed", "audit_failed", "design_failed"):
        return _apply_id(machine, verb, args)
    return _apply_simple(machine, verb)


def _record_artifact(manifest: dict, args: list) -> dict:
    if len(args) != 2:
        raise ValueError("record-artifact requires <key> <relpath>")
    manifest["artifacts"][args[0]] = args[1]
    return manifest


def _mutate(run_dir: Path, verb: str, args: list) -> dict:
    if verb == "record-artifact":
        return _save_after(run_dir, _record_artifact(_load(run_dir), args))
    return _apply_save(run_dir, verb, args)


def _apply_save(run_dir: Path, verb: str, args: list) -> dict:
    machine = RunMachine(_load(run_dir))
    _apply(machine, verb, args)
    return _save(machine, run_dir)


def _save_after(run_dir: Path, manifest: dict) -> dict:
    save_manifest(_manifest_path(run_dir), manifest)
    return manifest


def _run(argv: list) -> dict:
    if len(argv) < 3:
        raise ValueError(_USAGE)
    verb, run_dir = argv[1], Path(argv[2])
    if verb == "init":
        return _init(run_dir)
    if verb == "show":
        return _load(run_dir)
    if verb not in ("stage_complete", "approve", "validation_failed", "design_failed", "audit_failed",
                    "repair_complete", "needs_review", "fail", "record-artifact"):
        raise ValueError(_USAGE)
    _backup(run_dir, verb)
    return _mutate(run_dir, verb, argv[3:])


def main(argv: list) -> int:
    try:
        _emit(_run(argv))
        return 0
    except Exception as exc:
        print(f"FAILED {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
