"""Manifest-status laws for the checkpointable successor corpus runner."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace


_SCRIPT = Path(__file__).parents[1] / "scripts" / "typybench_successor_run.py"
_SPEC = spec_from_file_location("typybench_successor_run", _SCRIPT)
assert _SPEC is not None and _SPEC.loader is not None
_RUNNER = module_from_spec(_SPEC)
_SPEC.loader.exec_module(_RUNNER)


def _stats(summary):
    return SimpleNamespace(
        file_profiles=[SimpleNamespace(analysis_summary=summary)],
        failures=(),
        files_total=1,
        files_analyzed=1,
        files_failed=0,
        functions_seen=1,
        functions_annotated=1,
        params_annotated=1,
        returns_annotated=1,
        variables_annotated=0,
    )


def test_analysis_timeout_is_not_mislabeled_complete() -> None:
    record = _RUNNER._stats_record(
        _stats({
            "timed_out_body": True,
            "timed_out_execution": {
                "active_family": "CallableSummaryApplication",
            },
        }),
        25.0,
    )

    assert record["status"] == "timed_out"
    assert record["analysis_summary"]["timed_out_execution"] == {
        "active_family": "CallableSummaryApplication",
    }


def test_complete_analysis_remains_complete() -> None:
    record = _RUNNER._stats_record(
        _stats({"timed_out_body": False}), 5.0
    )

    assert record["status"] == "complete"


def _failed_stats(error):
    stats = _stats({"timed_out_body": False})
    stats.failures = ({"file": "<repository>", "error": error},)
    return stats


def test_killed_probe_is_distinct_from_a_failed_probe() -> None:
    killed = _RUNNER._stats_record(
        _failed_stats("engine probe killed: signal=SIGKILL"), 5.0)
    failed = _RUNNER._stats_record(
        _failed_stats("engine probe failed: exit=1"), 5.0)

    assert killed["status"] == "killed"
    assert failed["status"] == "failed"


def test_killed_probe_error_names_the_signal() -> None:
    import signal
    import subprocess
    import sys
    from archway_benchmarks.typybench_archway_emit import _probe_exit_error

    proc = subprocess.run([sys.executable, "-c",
                           "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"])

    assert _probe_exit_error("engine probe", proc.returncode) == (
        "engine probe killed: signal=SIGKILL")
    assert _probe_exit_error("engine probe", 3) == "engine probe failed: exit=3"
    assert proc.returncode == -signal.SIGKILL


def test_explicit_interpreter_is_passed_and_pinned(tmp_path, monkeypatch):
    import json
    import sys
    output = tmp_path / "run"
    calls = []
    monkeypatch.setattr(_RUNNER, "available_repos", lambda _root: ["example"])
    monkeypatch.setattr(_RUNNER, "untyped_source_root", lambda *_args: tmp_path)
    monkeypatch.setattr(_RUNNER, "_python_file_count", lambda _root: 1)
    monkeypatch.setattr(_RUNNER, "_git_revision", lambda _root: "pinned")
    def emit(**kwargs):
        calls.append(kwargs)
        return _stats({})
    monkeypatch.setattr(_RUNNER, "emit_archway_predictions", emit)
    monkeypatch.setattr(sys, "argv", [
        "runner", str(tmp_path), str(output), str(tmp_path),
        "--python-executable", sys.executable,
    ])
    _RUNNER.main()
    manifest = json.loads((output / "manifest.json").read_text())
    assert calls[0]["runner"] == (sys.executable,)
    assert manifest["execution_configuration"]["runner"] == [sys.executable]


def test_explicit_revisions_replace_git_lookup_for_exported_trees(tmp_path, monkeypatch):
    import json
    import sys
    output = tmp_path / "run"
    monkeypatch.setattr(_RUNNER, "available_repos", lambda _root: ["example"])
    monkeypatch.setattr(_RUNNER, "untyped_source_root", lambda *_args: tmp_path)
    monkeypatch.setattr(_RUNNER, "_python_file_count", lambda _root: 1)

    def no_git(_root):
        raise AssertionError("an explicit revision must not consult git")

    monkeypatch.setattr(_RUNNER, "_git_revision", no_git)
    monkeypatch.setattr(_RUNNER, "emit_archway_predictions", lambda **_kwargs: _stats({}))
    monkeypatch.setattr(sys, "argv", [
        "runner", str(tmp_path), str(output), str(tmp_path),
        "--python-executable", sys.executable,
        "--engine-revision", "e" * 40, "--benchmarks-revision", "b" * 40,
    ])
    _RUNNER.main()
    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["engine_revision"] == "e" * 40
    assert manifest["harness_revision"] == "b" * 40
