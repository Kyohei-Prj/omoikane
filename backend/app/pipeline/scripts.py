"""The single subprocess boundary to the authoritative omoikane scripts.

Exit code is the contract. Output is tee'd to the run's logs/ as evidence. Writes are
atomic so a crash mid-write leaves no partial file for the resume to trip on.
"""

import asyncio
import json
from dataclasses import dataclass, replace
from pathlib import Path

OMOIKANE_ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class ScriptResult:
    exit_code: int
    stdout: str
    stderr: str
    log_path: Path

    @property
    def ok(self) -> bool:
        return self.exit_code == 0


def write_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def _evidence(result: ScriptResult) -> str:
    return result.stdout + (f"\n{result.stderr}" if result.stderr else "")


async def run_script(script: str, *args: str, run_dir: Path,
                     log_name: str, root: Path = OMOIKANE_ROOT) -> ScriptResult:
    log_path = run_dir / "logs" / log_name
    result = await _exec(["uv", "run", "python", f"scripts/{script}", *args], root)
    write_atomic(log_path, _evidence(result))
    return replace(result, log_path=log_path)


async def transition(run_dir: Path, verb: str, *args: str,
                     root: Path = OMOIKANE_ROOT) -> str:
    result = await run_script("state/transition.py", verb, str(run_dir), *args,
                              run_dir=run_dir, log_name=f"transition-{verb}.txt", root=root)
    if not result.ok:
        raise RuntimeError(f"transition {verb} failed: {(result.stderr or result.stdout).strip()}")
    return json.loads(result.stdout)["status"]


async def record_state(run_dir: Path, status: str, stage: str, *, freeze: bool = False,
                       root: Path = OMOIKANE_ROOT) -> str:
    args = [str(run_dir), status, stage] + (["--freeze"] if freeze else [])
    result = await run_script("state/record_state.py", *args, run_dir=run_dir,
                              log_name=f"record-{status}.txt", root=root)
    if not result.ok:
        detail = (result.stderr or result.stdout).strip()
        raise RuntimeError(f"record_state {status} failed: {detail}")
    return json.loads(result.stdout)["status"]


async def _exec(cmd: list[str], cwd: Path) -> ScriptResult:
    proc = await asyncio.create_subprocess_exec(*cmd, cwd=cwd,
                                                stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.PIPE)
    out, err = await proc.communicate()
    return ScriptResult(proc.returncode, out.decode(), err.decode(), Path())