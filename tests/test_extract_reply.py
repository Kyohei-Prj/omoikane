import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def run_cli(*args):
    command = [sys.executable, "scripts/extract_reply.py", *args]
    return subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True)


def write_reply(tmp_path, text):
    reply_path = tmp_path / "reply.txt"
    reply_path.write_text(text, encoding="utf-8")
    return str(reply_path)


def test_wrapper_object_in_code_fence_yields_payload(tmp_path):
    reply = write_reply(tmp_path, 'prose\n```json\n{"cqs":[{"cq_id":"CQ-001"}]}\n```\n')
    result = run_cli("cqs", reply)
    assert result.returncode == 0
    assert json.loads(result.stdout) == [{"cq_id": "CQ-001"}]


def test_bare_array_reply_passes_through(tmp_path):
    reply = write_reply(tmp_path, '[{"cq_id":"CQ-001"}]')
    result = run_cli("cqs", reply)
    assert (result.returncode, json.loads(result.stdout)) == (0, [{"cq_id": "CQ-001"}])


def test_object_without_key_exits_1(tmp_path):
    reply = write_reply(tmp_path, '{"rules":[]}')
    result = run_cli("cqs", reply)
    assert result.returncode == 1
    assert "cqs" in result.stderr


def test_non_json_reply_exits_1(tmp_path):
    reply = write_reply(tmp_path, "no json here")
    result = run_cli("cqs", reply)
    assert result.returncode == 1
    assert "no JSON" in result.stderr


def test_wrong_argument_count_exits_2():
    result = run_cli("cqs")
    assert result.returncode == 2
    assert "usage" in result.stderr.lower()