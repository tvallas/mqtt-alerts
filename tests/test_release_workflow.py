"""Exercise the release freshness check against a real Git remote."""

import os
from pathlib import Path
import subprocess

import pytest
import yaml

WORKFLOW = (
    Path(__file__).resolve().parents[1] / ".github/workflows/semantic_release.yml"
)


@pytest.mark.parametrize("remote_state", ["current", "advanced", "unavailable"])
def test_release_freshness_check(tmp_path, remote_state):
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps = workflow["jobs"]["release"]["steps"]
    check = next(step for step in steps if step.get("id") == "current")
    release = next(step for step in steps if step.get("id") == "release")
    assert steps.index(check) < steps.index(release)
    assert release["if"] == "steps.current.outputs.release == 'true'"
    assert workflow["concurrency"]["cancel-in-progress"] is False

    remote = tmp_path / "remote.git"
    checkout = tmp_path / "checkout"
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
    }

    def git(*args, cwd=tmp_path):
        return subprocess.run(
            ["git", *args],
            cwd=cwd,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    git("init", "--bare", "--initial-branch=master", str(remote))
    git("clone", str(remote), str(checkout))
    git("commit", "--allow-empty", "-m", "feat: initial", cwd=checkout)
    git("push", "origin", "master", cwd=checkout)
    initial = git("rev-parse", "HEAD", cwd=checkout)

    if remote_state == "advanced":
        git("commit", "--allow-empty", "-m", "fix: newer", cwd=checkout)
        git("push", "origin", "master", cwd=checkout)
        git("checkout", "--detach", initial, cwd=checkout)
    elif remote_state == "unavailable":
        git("remote", "set-url", "origin", str(tmp_path / "missing"), cwd=checkout)

    output = tmp_path / "output"
    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", check["run"]],
        cwd=checkout,
        env={**env, "GITHUB_OUTPUT": str(output)},
        capture_output=True,
        text=True,
    )

    if remote_state == "unavailable":
        assert result.returncode != 0
        assert not output.exists()
    else:
        assert result.returncode == 0, result.stderr
        expected = "true" if remote_state == "current" else "false"
        assert output.read_text(encoding="utf-8") == f"release={expected}\n"
    assert git("rev-parse", "HEAD", cwd=checkout) == initial
