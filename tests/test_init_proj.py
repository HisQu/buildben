"""E2E test: scaffold a project, run its tests, then delete it."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Generator
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest


def _run(cmd: list[str], *, cwd: Path, env: dict[str, str]) -> None:
    """Run a command, and show stdout/stderr if it fails."""
    try:
        subprocess.run(
            cmd,
            cwd=str(cwd),
            env=env,
            check=True,
            text=True,
            capture_output=True,
        )
    except subprocess.CalledProcessError as e:
        msg = (
            "Command failed.\n"
            f"CMD: {cmd}\n"
            f"CWD: {cwd}\n"
            f"EXIT: {e.returncode}\n"
            f"STDOUT:\n{e.stdout}\n"
            f"STDERR:\n{e.stderr}\n"
        )
        raise AssertionError(msg) from e


def _project_env(project_root: Path) -> dict[str, str]:
    """Return an environment that can import buildben and a generated package.

    :param project_root: Generated project root.
    :return: Subprocess environment with local ``src`` paths prepended.
    """
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("BUBE_TEST_TMP_")
    }
    repo_src = Path(__file__).resolve().parents[1] / "src"
    src_paths = [str(repo_src), str(project_root / "src")]
    existing_pythonpath = env.get("PYTHONPATH")
    if existing_pythonpath:
        src_paths.append(existing_pythonpath)
    env["PYTHONPATH"] = os.pathsep.join(src_paths)
    env["BUBE_TEST_TMP_LAYOUT"] = "single-root"
    env["BUBE_TEST_TMP_ROOT"] = str(project_root / ".test-app")
    for variable, directory in (
        ("HOME", ".test-home"),
        ("USERPROFILE", ".test-home"),
        ("XDG_CONFIG_HOME", ".test-home/.config"),
        ("XDG_DATA_HOME", ".test-home/.local/share"),
        ("XDG_STATE_HOME", ".test-home/.local/state"),
        ("XDG_CACHE_HOME", ".test-home/.cache"),
    ):
        env[variable] = str(project_root / directory)
    return env


def _git_output(project_root: Path, *args: str) -> str:
    """Run Git in a temporary scaffold project and return standard output.

    :param project_root: Git repository root.
    :param args: Git command arguments after ``git``.
    :return: Stripped standard output.
    """
    result = subprocess.run(
        ["git", *args],
        cwd=project_root,
        check=False,
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout.strip()


def _initialize_worktree_test_repo(project_root: Path) -> str:
    """Commit a generated project on ``main`` for worktree recipe checks.

    :param project_root: Generated project root.
    :return: Initial commit SHA.
    """
    env = _project_env(project_root)
    for args in (
        ["git", "init", "--initial-branch=main"],
        ["git", "config", "user.name", "Buildben scaffold test"],
        ["git", "config", "user.email", "buildben-test@example.invalid"],
        ["git", "add", "--all"],
        ["git", "commit", "-m", "Initialize generated project"],
    ):
        _run(args, cwd=project_root, env=env)
    return _git_output(project_root, "rev-parse", "HEAD")


def _worktree_recipe_env(
    project_root: Path,
    tmp_path: Path,
    *,
    uv_status: int = 0,
) -> tuple[dict[str, str], Path]:
    """Mock the optional uv sync through Bash's startup hook without PATH edits.

    :param project_root: Generated project root.
    :param tmp_path: Temporary directory for the call log and hook.
    :param uv_status: Status returned by the mocked uv command.
    :return: Recipe environment and uv call log path.
    """
    bash_env = tmp_path / "worktree-test-bash-env"
    bash_env.write_text(
        "uv() {\n"
        '  printf \'%s\\n\' "$PWD" "${UV_PROJECT_ENVIRONMENT-}" "$*" >> "$WORKTREE_TEST_UV_LOG"\n'
        '  return "${WORKTREE_TEST_UV_STATUS:-0}"\n'
        "}\n",
        encoding="utf-8",
    )
    log_path = tmp_path / "worktree-test-uv.log"
    env = _project_env(project_root)
    env["BASH_ENV"] = str(bash_env)
    env["WORKTREE_TEST_UV_LOG"] = str(log_path)
    env["WORKTREE_TEST_UV_STATUS"] = str(uv_status)
    env["UV_PROJECT_ENVIRONMENT"] = str(tmp_path / "other-checkout" / ".venv")
    return env, log_path


def _run_just_recipe(
    project_root: Path,
    env: dict[str, str],
    *args: str,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a generated just recipe and retain its output for assertions.

    :param cwd: Directory from which to invoke just; defaults to the project root.
    :return: Captured just process result.
    """
    return subprocess.run(
        ["just", "--no-dotenv", "--justfile", str(project_root / "justfile"), *args],
        cwd=cwd or project_root,
        env=env,
        check=False,
        text=True,
        capture_output=True,
    )


def _generate_cli_project(
    target_dir: Path,
    name: str,
    *,
    frontend: str | None = None,
    environment: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Invoke init-proj through its public argparse command."""
    child_environment = dict(os.environ if environment is None else environment)
    source = Path(__file__).resolve().parents[1] / "src"
    child_environment["PYTHONPATH"] = os.pathsep.join(
        value for value in (str(source), child_environment.get("PYTHONPATH")) if value
    )
    command = [
        sys.executable,
        "-m",
        "buildben.cli",
        "init-proj",
        name,
        "--target-dir",
        str(target_dir),
    ]
    if frontend is not None:
        command.extend(("--frontend", frontend))
    return subprocess.run(
        command,
        cwd=target_dir,
        env=child_environment,
        check=False,
        text=True,
        capture_output=True,
    )


def test_init_proj_rejects_unsupported_frontend_choice(tmp_path: Path) -> None:
    """Reject unsupported frontend choices through argparse."""
    result = _generate_cli_project(tmp_path, "Sample", frontend="vue")

    assert result.returncode != 0
    assert not (tmp_path / "Sample").exists()


def test_default_generation_does_not_require_frontend_assets_or_tools(
    tmp_path: Path,
) -> None:
    """Generate a usable Python-only project without frontend executables."""
    result = _generate_cli_project(
        tmp_path,
        "DefaultProject",
        environment={**os.environ, "PATH": ""},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    project = tmp_path / "DefaultProject"
    assert not (project / "frontend").exists()
    dev_routines_root = project / "agents" / "dev"
    assert {file.name for file in dev_routines_root.iterdir()} == {
        "README.md",
        "example.sh",
        "example.py",
    }
    listing = _run_just_recipe(project, _project_env(project), "--list")
    assert listing.returncode == 0, listing.stdout + listing.stderr
    unavailable = _run_just_recipe(project, _project_env(project), "front", "dev")
    assert unavailable.returncode != 0


def test_default_generation_and_overwrite_refusal_preserve_destination(
    tmp_path: Path,
) -> None:
    """Preserve files on refusal and unmapped files on accepted overwrite."""
    result = _generate_cli_project(tmp_path, "Capitalized_Project")
    assert result.returncode == 0, result.stdout + result.stderr
    project = tmp_path / "Capitalized_Project"
    readme = project / "README.md"
    original = readme.read_bytes()
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        value
        for value in (
            str(Path(__file__).resolve().parents[1] / "src"),
            environment.get("PYTHONPATH"),
        )
        if value
    )
    retry = subprocess.run(
        [
            sys.executable,
            "-m",
            "buildben.cli",
            "init-proj",
            "Capitalized_Project",
            "--target-dir",
            str(tmp_path),
        ],
        cwd=tmp_path,
        env=environment,
        input="n\n",
        check=False,
        text=True,
        capture_output=True,
    )

    assert retry.returncode != 0
    assert readme.read_bytes() == original

    unmapped = project / "frontend" / "user-data.txt"
    unmapped.parent.mkdir(parents=True, exist_ok=True)
    unmapped.write_text("keep me", encoding="utf-8")
    readme.write_text("replace me", encoding="utf-8")
    accepted = subprocess.run(
        [
            sys.executable,
            "-m",
            "buildben.cli",
            "init-proj",
            "Capitalized_Project",
            "--target-dir",
            str(tmp_path),
            "--frontend",
            "react",
        ],
        cwd=tmp_path,
        env=environment,
        input="yes\n",
        check=False,
        text=True,
        capture_output=True,
    )
    assert accepted.returncode == 0, accepted.stdout + accepted.stderr
    assert readme.read_bytes() == original
    assert unmapped.read_text(encoding="utf-8") == "keep me"


def test_frontend_cli_generation_does_not_require_frontend_tools(
    tmp_path: Path,
) -> None:
    """Generate the frontend tree through the CLI with an empty tool PATH."""
    result = _generate_cli_project(
        tmp_path,
        "Capitalized_Frontend",
        frontend="react",
        environment={**os.environ, "PATH": ""},
    )

    assert result.returncode == 0, result.stdout + result.stderr
    project = tmp_path / "Capitalized_Frontend"
    assert (project / "agents" / "dev" / "example.py").is_file()
    listing = _run_just_recipe(project, _project_env(project), "--list", "front")
    assert listing.returncode == 0, listing.stdout + listing.stderr


def test_react_preparation_builds_only_the_private_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Package built assets and remove frontend intermediates from a snapshot."""
    result = _generate_cli_project(tmp_path, "PreparedReact", frontend="react")
    assert result.returncode == 0, result.stdout + result.stderr
    project = tmp_path / "PreparedReact"
    frontend = project / "frontend"
    lock_bytes = (frontend / "bun.lock").read_bytes()
    (frontend / "node_modules").mkdir()
    (frontend / "node_modules" / "fixture").write_text("temporary", encoding="utf-8")

    module_path = project / "src" / "PreparedReact_distr" / "prepare.py"
    specification = importlib.util.spec_from_file_location(
        "prepared_react", module_path
    )
    assert specification is not None and specification.loader is not None
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    calls: list[tuple[list[str], Path]] = []

    def run(command: list[str], *, cwd: Path, check: bool) -> None:
        assert check is True
        calls.append((command, cwd))
        if command[1:] == ["run", "build"]:
            output = cwd / "dist"
            (output / "assets").mkdir(parents=True)
            (output / "index.html").write_text(
                "<main>private build</main>", encoding="utf-8"
            )
            (output / "assets" / "app.js").write_text(
                "console.log('private build')", encoding="utf-8"
            )

    monkeypatch.setenv("BUN", "bun-fixture")
    monkeypatch.setattr(subprocess, "run", run)
    module.prepare_project(project)

    assert calls == [
        (["bun-fixture", "install", "--frozen-lockfile"], frontend),
        (["bun-fixture", "run", "build"], frontend),
    ]
    assert (frontend / "bun.lock").read_bytes() == lock_bytes
    assert not (frontend / "node_modules").exists()
    assert not (frontend / "dist").exists()
    web = project / "src" / "PreparedReact" / "_web"
    assert (web / "index.html").read_text(encoding="utf-8") == (
        "<main>private build</main>"
    )
    assert (web / "assets" / "app.js").is_file()


@pytest.mark.skipif(
    os.environ.get("BUILDBEN_FRONTEND_SMOKE") != "1",
    reason="real frontend consumer requires explicit opt-in",
)
def test_frontend_consumer_and_installed_wheel(tmp_path: Path) -> None:
    """Exercise real frontend recipes and installed wheel template assets."""
    for command in ("node", "bun", "just", "uv"):
        assert shutil.which(command), f"{command} is required for frontend smoke"

    result = _generate_cli_project(tmp_path, "Frontend_Consumer", frontend="react")
    assert result.returncode == 0, result.stdout + result.stderr
    project = tmp_path / "Frontend_Consumer"
    frontend = project / "frontend"
    manifest = frontend / "package.json"
    lockfile = frontend / "bun.lock"
    manifest_bytes = manifest.read_bytes()
    lock_bytes = lockfile.read_bytes()
    environment = _project_env(project)

    listing = _run_just_recipe(project, environment, "--list")
    assert listing.returncode == 0, listing.stdout + listing.stderr
    assert "[Frontend]" in listing.stdout
    assert "front" in listing.stdout
    frontend_listing = _run_just_recipe(project, environment, "--list", "front")
    assert frontend_listing.returncode == 0, (
        frontend_listing.stdout + frontend_listing.stderr
    )
    for recipe in ("sync", "dev", "check", "test", "build"):
        assert recipe in frontend_listing.stdout

    for _ in range(2):
        sync = _run_just_recipe(project, environment, "front", "sync")
        assert sync.returncode == 0, sync.stdout + sync.stderr
        assert manifest.read_bytes() == manifest_bytes
        assert lockfile.read_bytes() == lock_bytes

    manifest_data = json.loads(manifest_bytes)
    manifest_data["dependencies"]["react"] = "19.3.0"
    try:
        manifest.write_text(json.dumps(manifest_data), encoding="utf-8")
        mismatch = _run_just_recipe(project, environment, "front", "sync")
        assert mismatch.returncode != 0
        assert lockfile.read_bytes() == lock_bytes
    finally:
        manifest.write_bytes(manifest_bytes)

    for recipe in ("check", "test", "build"):
        outcome = _run_just_recipe(project, environment, "front", recipe)
        assert outcome.returncode == 0, outcome.stdout + outcome.stderr
    assert (frontend / "dist" / "index.html").is_file()
    assert tuple((frontend / "dist" / "assets").glob("*"))
    nested = _run_just_recipe(
        project, environment, "front", "check", cwd=frontend / "src"
    )
    assert nested.returncode == 0, nested.stdout + nested.stderr

    app = frontend / "src" / "App.tsx"
    app_bytes = app.read_bytes()
    try:
        app.write_text(
            app.read_text(encoding="utf-8")
            + "\nconst invalid: number = 'type error';\n",
            encoding="utf-8",
        )
        for recipe in ("check", "build"):
            outcome = _run_just_recipe(project, environment, "front", recipe)
            assert outcome.returncode != 0
    finally:
        app.write_bytes(app_bytes)

    repository = Path(__file__).resolve().parents[1]
    wheel_dir = tmp_path / "wheels"
    wheel_dir.mkdir()
    clean_environment = os.environ.copy()
    clean_environment.pop("PYTHONPATH", None)
    _run(
        [
            "uv",
            "build",
            "--wheel",
            "--no-sources",
            "--out-dir",
            str(wheel_dir),
        ],
        cwd=repository,
        env=clean_environment,
    )
    wheels = tuple(wheel_dir.glob("*.whl"))
    assert len(wheels) == 1
    environment_root = tmp_path / "installed-venv"
    _run(
        ["uv", "venv", "--python", sys.executable, str(environment_root)],
        cwd=tmp_path,
        env=clean_environment,
    )
    installed_python = environment_root / "bin" / "python"
    _run(
        [
            "uv",
            "pip",
            "install",
            "--offline",
            "--no-deps",
            "--python",
            str(installed_python),
            str(wheels[0]),
        ],
        cwd=tmp_path,
        env=clean_environment,
    )
    packaged_root = tmp_path / "packaged-consumer"
    packaged_root.mkdir()
    installed_environment = os.environ.copy()
    installed_environment.pop("PYTHONPATH", None)
    installed = subprocess.run(
        [
            str(installed_python),
            "-I",
            "-m",
            "buildben.cli",
            "init-proj",
            "PackagedFrontend",
            "--target-dir",
            str(packaged_root),
            "--frontend",
            "react",
        ],
        cwd=tmp_path,
        env=installed_environment,
        check=False,
        text=True,
        capture_output=True,
    )
    assert installed.returncode == 0, installed.stdout + installed.stderr
    packaged_project = packaged_root / "PackagedFrontend"
    packaged_sync = _run_just_recipe(
        packaged_project, installed_environment, "front", "sync"
    )
    assert packaged_sync.returncode == 0, packaged_sync.stdout + packaged_sync.stderr


@pytest.fixture()
def bube_test_project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[Path, None, None]:
    """Create a scaffolded project named 'bube_test_tmp' and remove it later."""
    # == Import the real scaffolder =============================================
    import buildben.init_proj as scaffolder

    # -- Make the test non-interactive -----------------------------------------
    # > If warn_dir_overwrite ever prompts, CI will hang.
    monkeypatch.setattr(scaffolder.utils, "warn_dir_overwrite", lambda _p: None)

    # -- Scaffold ---------------------------------------------------------------
    args = argparse.Namespace(
        name="bube_test_tmp",
        target_dir=str(tmp_path),
        git_init=False,
        github_user="github-user",
        frontend=None,
    )
    scaffolder._run(args)
    proot = tmp_path / "bube_test_tmp"

    try:
        yield proot
    finally:
        shutil.rmtree(proot, ignore_errors=True)


def test_scaffolded_project_runs_pytest(bube_test_project: Path) -> None:
    """Run pytest inside the generated project."""
    proot = bube_test_project
    proj_name = "bube_test_tmp"
    from support_native_release import pin_fixture_sdk, sdk_authoring_environment

    uv = shutil.which("uv")
    assert uv is not None, "Generated editable lifecycle checks require uv."
    environment, revision, _ = sdk_authoring_environment(proot)
    pin_fixture_sdk(proot, revision)
    for key in (
        "VIRTUAL_ENV",
        "PYTHONPATH",
        "PYTHONHOME",
        "UV_ACTIVE",
        "UV_PROJECT_ENVIRONMENT",
        "UV_NO_SYNC",
    ):
        environment.pop(key, None)
    environment["UV_PROJECT_ENVIRONMENT"] = str(proot / ".venv")
    environment["PYTHONPATH"] = os.pathsep.join(
        item for item in (str(proot / "src"), environment.get("PYTHONPATH", "")) if item
    )
    for arguments in (
        ("lock", "--python", sys.executable),
        ("sync", "--locked", "--no-default-groups", "--python", sys.executable),
    ):
        _run([uv, *arguments], cwd=proot, env=environment)
    environment["UV_NO_SYNC"] = "1"

    # == Compile generated modules and run their package tests
    _run(
        [sys.executable, "-m", "compileall", "-q", str(proot / "src" / proj_name)],
        cwd=proot,
        env=_project_env(proot),
    )
    _run([sys.executable, "-m", "pytest", "-q"], cwd=proot, env=environment)


def test_scaffolded_release_publisher_runs_without_buildben_installed(
    bube_test_project: Path,
) -> None:
    """Run the generated release publisher without site-packages or BuildBen."""
    project_root = bube_test_project
    package = "bube_test_tmp_dev"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(project_root / "src")
    result = subprocess.run(
        [sys.executable, "-S", "-m", f"{package}.packaging.release_assets", "--help"],
        cwd=project_root,
        env=env,
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def _runtime_command(project_root: Path, *arguments: str) -> str:
    """Run the generated CLI with isolated configuration files.

    :param project_root: Generated project containing the source package.
    :param arguments: Arguments for the generated module entry point.
    :return: Standard output after a successful command.
    """
    result = subprocess.run(
        [sys.executable, "-m", "bube_test_tmp", *arguments],
        cwd=project_root,
        env=_project_env(project_root),
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def test_scaffolded_project_runs_apprc_configuration(bube_test_project: Path) -> None:
    """Exercise generated AppRC configuration and isolated user preferences."""
    project = bube_test_project
    help_text = _runtime_command(project, "--help")
    assert "app" in help_text
    assert "launch" in help_text
    diagnose = json.loads(_runtime_command(project, "diagnose", "--json"))
    assert diagnose["paths"]["config"] == str(project / ".test-app" / "config")
    paths = json.loads(_runtime_command(project, "app", "paths", "--json"))
    assert paths["paths"]["config"] == str(project / ".test-app" / "config")
    assert paths["exists"]["config"] is False
    assert not (project / ".test-app" / "config").exists()
    _runtime_command(project, "app", "doctor")
    assert not (project / ".test-app" / "config").exists()
    _runtime_command(project, "config", "setup", "--yes")
    _runtime_command(project, "app", "doctor")
    initial = json.loads(_runtime_command(project, "config", "show", "--json"))
    assert initial["config"]["message"] == "Hello from bube_test_tmp"
    _runtime_command(
        project, "config", "set", "app.message", "Saved value", "--scope", "user"
    )
    saved = json.loads(_runtime_command(project, "config", "show", "--json"))
    assert saved["config"]["message"] == "Saved value"
    assert (project / ".test-app" / "config" / "apprc.user.env").is_file()
    env = _project_env(project)
    env["BUBE_TEST_TMP_MESSAGE"] = "Environment override"
    overridden = subprocess.run(
        [sys.executable, "-m", "bube_test_tmp", "config", "show", "--json"],
        cwd=project,
        env=env,
        capture_output=True,
        check=False,
        text=True,
    )
    assert overridden.returncode == 0, overridden.stdout + overridden.stderr
    assert json.loads(overridden.stdout)["config"]["message"] == "Environment override"


def test_generated_python_passes_quality_checks(bube_test_project: Path) -> None:
    """Check generated imports and downstream use of AppRC's public types."""
    env = _project_env(bube_test_project)
    for command in (
        [sys.executable, "-m", "ruff", "check", "."],
        [sys.executable, "-m", "ruff", "format", "--check", "."],
        [sys.executable, "-m", "pyright", "--pythonpath", sys.executable],
    ):
        _run(command, cwd=bube_test_project, env=env)


def test_buildben_help_hides_unimplemented_database_command() -> None:
    """Assert unfinished data scaffolding is not exposed in the public CLI."""
    result = subprocess.run(
        [sys.executable, "-m", "buildben.cli", "--help"],
        cwd=str(Path(__file__).resolve().parents[1]),
        env=os.environ.copy(),
        check=True,
        text=True,
        capture_output=True,
    )

    assert "init-database" not in result.stdout
    assert "data" not in result.stdout


def test_scaffolded_worktree_create_handles_spaces_and_overrides_inherited_uv_env(
    bube_test_project: Path,
    tmp_path: Path,
) -> None:
    """Create the worktree and sync uv into its own environment directory."""
    project_root = bube_test_project
    main_commit = _initialize_worktree_test_repo(project_root)
    env, uv_log = _worktree_recipe_env(project_root, tmp_path)
    inherited_environment = env["UV_PROJECT_ENVIRONMENT"]
    destination_parent = tmp_path / "worktree destinations"
    destination_parent.mkdir()
    destination = destination_parent / "parser trial"

    result = _run_just_recipe(
        project_root,
        env,
        "worktree-create",
        "feature/parser",
        str(destination),
        "main",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert _git_output(destination, "rev-parse", "HEAD") == main_commit
    assert _git_output(destination, "branch", "--show-current") == "feature/parser"
    assert uv_log.read_text(encoding="utf-8").splitlines() == [
        str(destination),
        str(destination / ".venv"),
        "sync --locked --all-extras --all-groups",
    ]
    assert env["UV_PROJECT_ENVIRONMENT"] == inherited_environment
    assert _git_output(project_root, "status", "--porcelain") == ""


def test_scaffolded_worktree_create_retains_checkout_when_uv_sync_fails(
    bube_test_project: Path,
    tmp_path: Path,
) -> None:
    """Keep a created worktree available when dependency setup returns an error."""
    project_root = bube_test_project
    _initialize_worktree_test_repo(project_root)
    env, _uv_log = _worktree_recipe_env(project_root, tmp_path, uv_status=23)
    destination = tmp_path / "retained worktree"

    result = _run_just_recipe(
        project_root,
        env,
        "worktree-create",
        "feature/needs-inspection",
        str(destination),
        "main",
    )

    assert result.returncode == 23
    assert f"retained worktree for inspection: {destination}" in result.stderr
    assert destination.is_dir()
    assert (
        _git_output(destination, "branch", "--show-current")
        == "feature/needs-inspection"
    )


def test_scaffolded_worktree_create_rejects_shell_text_as_a_branch(
    bube_test_project: Path,
    tmp_path: Path,
) -> None:
    """Reject invalid branch text without evaluating it as shell code."""
    project_root = bube_test_project
    _initialize_worktree_test_repo(project_root)
    env, _uv_log = _worktree_recipe_env(project_root, tmp_path)
    marker = tmp_path / "shell-injection-marker"
    destination = tmp_path / "should-not-exist"

    result = _run_just_recipe(
        project_root,
        env,
        "worktree-create",
        f"feature/$(touch {marker})",
        str(destination),
        "main",
    )

    assert result.returncode != 0
    assert "Invalid Git branch name." in result.stderr
    assert not marker.exists()
    assert not destination.exists()

    nested_destination = project_root / "nested worktree"
    path_result = _run_just_recipe(
        project_root,
        env,
        "worktree-create",
        "feature/nested",
        str(nested_destination),
        "main",
    )

    assert path_result.returncode != 0
    assert "outside every existing Git worktree" in path_result.stderr
    assert not nested_destination.exists()


def test_scaffolded_worktree_remove_refuses_main_dirty_and_unmerged_checkouts(
    bube_test_project: Path,
    tmp_path: Path,
) -> None:
    """Refuse cleanup when it could discard the main, dirty, or unmerged worktree."""
    project_root = bube_test_project
    _initialize_worktree_test_repo(project_root)
    env, _uv_log = _worktree_recipe_env(project_root, tmp_path)

    main_result = _run_just_recipe(project_root, env, "worktree-remove", ".")
    assert main_result.returncode != 0
    assert "main worktree" in main_result.stderr

    destination = tmp_path / "feature checkout"
    created = _run_just_recipe(
        project_root,
        env,
        "worktree-create",
        "feature/unmerged",
        str(destination),
        "main",
    )
    assert created.returncode == 0, created.stdout + created.stderr

    (destination / "untracked.txt").write_text("keep me\n", encoding="utf-8")
    dirty_result = _run_just_recipe(
        project_root,
        env,
        "worktree-remove",
        str(destination),
    )
    assert dirty_result.returncode != 0
    assert "dirty worktree" in dirty_result.stderr
    assert destination.is_dir()

    (destination / "untracked.txt").unlink()
    (destination / "feature.txt").write_text("branch-only change\n", encoding="utf-8")
    _run(["git", "add", "feature.txt"], cwd=destination, env=env)
    _run(["git", "commit", "-m", "Add branch-only change"], cwd=destination, env=env)
    unmerged_result = _run_just_recipe(
        project_root,
        env,
        "worktree-remove",
        str(destination),
    )
    assert unmerged_result.returncode != 0
    assert "not merged into local main" in unmerged_result.stderr
    assert destination.is_dir()
    assert _git_output(destination, "branch", "--show-current") == "feature/unmerged"


def test_scaffolded_worktree_create_rejects_option_like_branch(
    bube_test_project: Path,
    tmp_path: Path,
) -> None:
    """Validate local branch syntax before invoking worktree creation."""
    project_root = bube_test_project
    _initialize_worktree_test_repo(project_root)
    env, _uv_log = _worktree_recipe_env(project_root, tmp_path)
    destination = tmp_path / "invalid branch checkout"

    result = _run_just_recipe(
        project_root, env, "worktree-create", "-invalid", str(destination), "main"
    )

    assert result.returncode == 2
    assert "Invalid Git branch name." in result.stderr
    assert not destination.exists()


def test_scaffolded_worktree_remove_refuses_current_and_nested_checkouts(
    bube_test_project: Path,
    tmp_path: Path,
) -> None:
    """Protect the calling checkout and registered worktrees nested in each other."""
    project_root = bube_test_project
    _initialize_worktree_test_repo(project_root)
    env, _uv_log = _worktree_recipe_env(project_root, tmp_path)
    destination = tmp_path / "outer checkout"
    _run(
        ["git", "worktree", "add", "-b", "feature/outer", str(destination), "main"],
        cwd=project_root,
        env=env,
    )
    current_result = _run_just_recipe(destination, env, "worktree-remove", ".")
    assert current_result.returncode == 2
    assert "current worktree" in current_result.stderr
    assert destination.is_dir()

    nested = destination / "nested checkout"
    _run(
        ["git", "worktree", "add", "-b", "feature/nested", str(nested), "main"],
        cwd=project_root,
        env=env,
    )
    # > Ignored nested files leave the outer checkout clean, exercising the guard.
    _run(
        [
            "git",
            "-C",
            str(destination),
            "config",
            "core.excludesFile",
            str(tmp_path / "nested-ignore"),
        ],
        cwd=project_root,
        env=env,
    )
    (tmp_path / "nested-ignore").write_text("nested checkout/\n", encoding="utf-8")
    assert _git_output(destination, "status", "--porcelain") == ""

    for selected in (destination, nested):
        result = _run_just_recipe(
            project_root, env, "worktree-remove", str(selected), "true"
        )
        assert result.returncode == 2
        assert "nested Git worktrees" in result.stderr
        assert destination.is_dir()
        assert nested.is_dir()
        assert _git_output(
            project_root, "show-ref", "--verify", "refs/heads/feature/outer"
        )
        assert _git_output(
            project_root, "show-ref", "--verify", "refs/heads/feature/nested"
        )


def test_scaffolded_worktree_remove_deletes_only_an_explicitly_selected_branch(
    bube_test_project: Path,
    tmp_path: Path,
) -> None:
    """Keep branches by default and delete only the selected branch on request."""
    project_root = bube_test_project
    _initialize_worktree_test_repo(project_root)
    env, _uv_log = _worktree_recipe_env(project_root, tmp_path)
    _run(["git", "branch", "feature/unrelated"], cwd=project_root, env=env)

    retained_destination = tmp_path / "retained branch checkout"
    created = _run_just_recipe(
        project_root,
        env,
        "worktree-create",
        "feature/retained",
        str(retained_destination),
        "main",
    )
    assert created.returncode == 0, created.stdout + created.stderr
    removed = _run_just_recipe(
        project_root,
        env,
        "worktree-remove",
        str(retained_destination),
    )
    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert not retained_destination.exists()
    assert _git_output(
        project_root, "show-ref", "--verify", "refs/heads/feature/retained"
    )

    deleted_destination = tmp_path / "deleted branch checkout"
    created = _run_just_recipe(
        project_root,
        env,
        "worktree-create",
        "feature/selected-for-deletion",
        str(deleted_destination),
        "main",
    )
    assert created.returncode == 0, created.stdout + created.stderr
    removed = _run_just_recipe(
        project_root,
        env,
        "worktree-remove",
        str(deleted_destination),
        "true",
    )
    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert not deleted_destination.exists()
    assert _git_output(
        project_root, "show-ref", "--verify", "refs/heads/feature/unrelated"
    )
    remaining_branch = subprocess.run(
        [
            "git",
            "show-ref",
            "--verify",
            "--quiet",
            "refs/heads/feature/selected-for-deletion",
        ],
        cwd=project_root,
        check=False,
        text=True,
        capture_output=True,
    )
    assert remaining_branch.returncode == 1


def test_scaffolded_project_includes_project_changelog(
    bube_test_project: Path,
) -> None:
    """Assert generated projects include a project-filled changelog."""
    changelog_path = bube_test_project / "CHANGELOG.md"

    assert changelog_path.is_file()

    changelog_text = changelog_path.read_text(encoding="utf-8")
    assert "bube_test_tmp" in changelog_text
    assert "0.1.0" in changelog_text
    assert "## [Unreleased]" in changelog_text
    assert "## [0.1.0] - " in changelog_text
    assert "### ✨ Added" in changelog_text
    assert "### 🛠️ Changed" in changelog_text
    assert "### 🗑️ Deprecated" in changelog_text
    assert "### 🔥 Removed" in changelog_text
    assert "### 🐛 Fixed" in changelog_text
    assert "### 🔒 Security" in changelog_text
    assert "### 💥 Breaking changes" not in changelog_text
    contributing = (bube_test_project / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert "**Breaking:** 💥" in contributing
    assert "[Unreleased]:" not in changelog_text
    assert "[0.1.0]:" not in changelog_text
    assert "[\\[0.1.0\\] - " in changelog_text
    assert "(#010---" in changelog_text
    assert "<my_project>" not in changelog_text
    assert "<project_name>" not in changelog_text
    assert "<initial_version>" not in changelog_text
    assert "<scaffold_date>" not in changelog_text
    assert "<bb_date>" not in changelog_text
    assert "<bb_today>" not in changelog_text
    assert "{my_project}" not in changelog_text
    assert "{project_name}" not in changelog_text
    assert "{initial_version}" not in changelog_text
    assert "{scaffold_date}" not in changelog_text
    assert "{bb_date}" not in changelog_text
    assert "{bb_today}" not in changelog_text


def test_scaffolded_release_helper_extracts_cumulative_beta_notes(
    bube_test_project: Path, tmp_path: Path
) -> None:
    """Generate the exact beta's GitHub notes with the scaffolded helper."""
    changelog = (bube_test_project / "CHANGELOG.md").read_text(encoding="utf-8")
    initial = re.search(r"^## \[0\.1\.0\] - ", changelog, re.MULTILINE)
    assert initial is not None
    unreleased_start = changelog.index("## [Unreleased]")
    categories = re.findall(
        r"^### .+$", changelog[unreleased_start : initial.start()], re.MULTILINE
    )
    empty_unreleased = "\n\n".join(("## [Unreleased]", *categories))
    target_notes = (
        "## [0.2.0] - 2026-11-23 (b2)\n\n"
        "### ✨ Added\n\n- Introduce Preview installs.\n\n"
        "### 🐛 Fixed\n\n- Fix a preview update issue.\n\n"
    )
    prepared = tmp_path / "CHANGELOG.md"
    prepared.write_text(
        changelog[:unreleased_start]
        + empty_unreleased
        + "\n\n"
        + target_notes
        + changelog[initial.start() :],
        encoding="utf-8",
    )
    notes = tmp_path / "notes.md"
    helper = bube_test_project / "src/bube_test_tmp_dev/packaging/release_notes.py"
    result = subprocess.run(
        [
            sys.executable,
            str(helper),
            "0.2.0b2",
            "--changelog",
            str(prepared),
            "--tag",
            "v0.2.0b2",
            "--project-version",
            "0.2.0b2",
            "--output",
            str(notes),
        ],
        cwd=bube_test_project,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert notes.read_text(encoding="utf-8") == (
        "## ✨ Added\n\n- Introduce Preview installs.\n\n"
        "## 🐛 Fixed\n\n- Fix a preview update issue.\n"
    )


def test_scaffold_copy_preserves_active_pass_artifacts(tmp_path: Path) -> None:
    """Keep active pass artifacts unchanged when copying scaffold templates."""
    import buildben.init_proj as scaffolder

    project_root = tmp_path / "active project"
    project_root.mkdir()
    documents = project_root / "agents" / "draft-pr"
    documents.mkdir(parents=True)
    todo = documents / "TODO.md"
    plan = documents / "PLAN.md"
    design = documents / "DESIGN.md"
    goal = documents / "GOAL.md"
    todo_bytes = b"# Active Pass\n\n- [ ] Complete the selected work\n"
    plan_bytes = b"# Plan\n\nComplete the selected work without losing tasks.\n"
    design_bytes = b"# Design\n\nPreserve the settled design.\n"
    todo.write_bytes(todo_bytes)
    plan.write_bytes(plan_bytes)
    design.write_bytes(design_bytes)
    goal_bytes = b"# Goal\n\nPreserve the accepted objective.\n"
    goal.write_bytes(goal_bytes)
    legacy_todo = project_root / "TODO.md"
    legacy_plan = project_root / "PLAN.md"
    legacy_todo.write_bytes(todo_bytes)
    legacy_plan.write_bytes(plan_bytes)

    transfers = scaffolder._project_template_transfers(
        project_root, "sample_project", frontend=False
    )
    for destination in transfers.values():
        destination.parent.mkdir(parents=True, exist_ok=True)
    scaffolder.utils.copy_templates(
        transfers, Path(scaffolder.__file__).resolve().parent / "_templates_proj"
    )

    assert todo.read_bytes() == todo_bytes
    assert plan.read_bytes() == plan_bytes
    assert design.read_bytes() == design_bytes
    assert goal.read_bytes() == goal_bytes
    assert legacy_todo.read_bytes() == todo_bytes
    assert legacy_plan.read_bytes() == plan_bytes

    scratch = project_root / "agents" / "tmp"
    scratch.mkdir()
    (scratch / "experiment.md").write_text("Temporary evidence", encoding="utf-8")
    _git_output(project_root, "init")
    _git_output(project_root, "add", "--", "agents")
    staged = _git_output(
        project_root,
        "diff",
        "--cached",
        "--name-only",
        "--",
        "agents/draft-pr",
        "agents/tmp",
    )
    assert staged.splitlines() == ["agents/draft-pr/DESIGN.md"]


def test_scaffolded_project_includes_project_backlog(
    bube_test_project: Path,
) -> None:
    """Generate a durable backlog without creating active pass artifacts."""
    assert (bube_test_project / "BACKLOG.md").is_file()
    assert not (bube_test_project / "GOAL.md").exists()
    assert not (bube_test_project / "TODO.md").exists()
    assert not (bube_test_project / "PLAN.md").exists()
    assert not (bube_test_project / "DESIGN.md").exists()
    assert not (bube_test_project / "agents" / "draft-pr").exists()


def test_scaffolded_project_includes_agent_harness_settings(
    bube_test_project: Path,
) -> None:
    """Generate Claude Code and Codex settings where each harness reads them.

    :param bube_test_project: Project generated for this test.
    :return: None.
    """
    import tomllib

    settings = json.loads(
        (bube_test_project / ".claude" / "settings.json").read_text(encoding="utf-8")
    )
    assert settings["$schema"] == (
        "https://json.schemastore.org/claude-code-settings.json"
    )
    assert set(settings) == {"$schema", "permissions"}
    assert set(settings["permissions"]) == {"allow"}
    allowed = settings["permissions"]["allow"]
    assert "Bash(uv run pytest:*)" in allowed
    justfile = (bube_test_project / "justfile").read_text(encoding="utf-8")
    recipes = set(re.findall(r"(?m)^([A-Za-z][\w-]*)\b[^\n:=]*:(?!=)", justfile))
    for rule in allowed:
        command = re.fullmatch(r"Bash\((.+):\*\)", rule)
        assert command, rule
        assert not re.search(r"push|release|publish", command[1]), rule
        words = command[1].split()
        if words[0] == "just" and not words[1].startswith("-"):
            assert words[1] in recipes, rule

    codex = bube_test_project / ".codex"
    assert [path.name for path in codex.iterdir()] == ["config.toml"]
    assert "shell_environment_policy" in tomllib.loads(
        (codex / "config.toml").read_text(encoding="utf-8")
    )

    _git_output(bube_test_project, "init")
    local = ".claude/settings.local.json"
    worktree = ".claude/worktrees/feature/file.txt"
    ignored = subprocess.run(
        ["git", "check-ignore", "--", local, worktree, ".claude/settings.json"],
        cwd=bube_test_project,
        check=False,
        text=True,
        capture_output=True,
    )
    assert ignored.stdout.splitlines() == [local, worktree]


def test_scaffolded_project_includes_typer_cli_scaffold(
    bube_test_project: Path,
) -> None:
    """Assert generated projects include the package-level Typer CLI scaffold."""
    proot = bube_test_project
    proj_name = "bube_test_tmp"
    package_root = proot / "src" / proj_name

    expected_files = [
        package_root / "main.py",
        package_root / "__main__.py",
        package_root / "cli" / "__init__.py",
        package_root / "cli" / "app.py",
    ]
    for expected_file in expected_files:
        assert expected_file.is_file(), expected_file

    generated_text = "\n\n".join(
        path.read_text(encoding="utf-8") for path in expected_files
    )
    for placeholder in (
        "{my_project}",
        "<my_project>",
        "{github_username}",
        "<github_username>",
    ):
        assert placeholder not in generated_text


def test_scaffolded_release_push_updates_main_and_tag_together(
    bube_test_project: Path,
    tmp_path: Path,
) -> None:
    """Publish one prepared commit and its annotated tag to a test remote.

    :param bube_test_project: Generated project under test.
    :param tmp_path: Temporary parent for the bare Git remote.
    :return: None.
    """
    proot = bube_test_project
    env = _project_env(proot)
    remote = tmp_path / "release-remote.git"

    policy = subprocess.run(
        ["just", "--evaluate", "RELEASE_PYPI"],
        cwd=proot,
        env=env,
        check=True,
        text=True,
        capture_output=True,
    )
    assert policy.stdout == "false"

    _run(["git", "init", "--initial-branch", "main"], cwd=proot, env=env)
    _run(["git", "config", "user.email", "test@example.com"], cwd=proot, env=env)
    _run(["git", "config", "user.name", "Buildben Test"], cwd=proot, env=env)
    _run(["git", "config", "commit.gpgsign", "false"], cwd=proot, env=env)
    _run(["git", "config", "tag.gpgsign", "false"], cwd=proot, env=env)
    _run(["git", "add", "."], cwd=proot, env=env)
    _run(["git", "commit", "-m", "Prepared release"], cwd=proot, env=env)
    _run(["git", "tag", "-a", "v0.1.0", "-m", "Release v0.1.0"], cwd=proot, env=env)
    _run(["git", "init", "--bare", str(remote)], cwd=tmp_path, env=env)
    _run(["git", "remote", "add", "origin", str(remote)], cwd=proot, env=env)

    missing_tag = subprocess.run(
        ["just", "release-push", "v0.1.1"],
        cwd=proot,
        env=env,
        check=False,
        text=True,
        capture_output=True,
    )
    assert missing_tag.returncode != 0
    assert "Annotated local tag v0.1.1 does not exist" in missing_tag.stderr

    from support_release import write_release_fixture

    tag = "v0.1.0"
    commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=proot, text=True
    ).strip()
    bundle = proot / ".cache" / "release-bundles" / tag
    assets = bundle / "assets"
    assets.mkdir(parents=True)
    names = write_release_fixture(
        assets,
        app_id="bube_test_tmp",
        distribution="bube_test_tmp",
        version=tag[1:],
        commit=commit,
    )
    (bundle / "commit").write_text(commit + "\n", encoding="utf-8")
    (bundle / "release-notes.md").write_text(
        "Fixture release notes\n", encoding="utf-8"
    )
    import hashlib

    (bundle / "bundle.sha256").write_text(
        "".join(
            f"{hashlib.sha256((bundle / name).read_bytes()).hexdigest()}  {name}\n"
            for name in (
                "commit",
                "release-notes.md",
                *(f"assets/{name}" for name in names),
            )
        ),
        encoding="utf-8",
    )
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_gh = fake_bin / "gh"
    fake_gh.write_text(
        f"""#!{sys.executable}
import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

if sys.argv[1:] == ["auth", "status"]:
    sys.exit(0)
assert sys.argv[1] == "api"
method = sys.argv[sys.argv.index("--method") + 1]
endpoint = urlsplit(sys.argv[-1]).path
directory = Path(os.environ["FIXTURE_RELEASE_ASSETS"])
files = sorted(directory.iterdir())
state = Path(os.environ["FIXTURE_RELEASE_STATE"])
if endpoint.endswith("/git/ref/tags/v0.1.0"):
    tag_sha = subprocess.check_output(
        ["git", "--git-dir", os.environ["FIXTURE_REMOTE"], "rev-parse", "refs/tags/v0.1.0"],
        text=True,
    ).strip()
    print(json.dumps({{"object": {{"type": "tag", "sha": tag_sha}}}}))
elif "/git/tags/" in endpoint:
    print(json.dumps({{"object": {{"type": "commit", "sha": os.environ["FIXTURE_COMMIT"]}}}}))
elif "/releases/assets/" in endpoint:
    sys.stdout.buffer.write(files[int(endpoint.rsplit("/", 1)[1]) - 1].read_bytes())
elif endpoint.endswith("/releases") and method == "GET":
    release = {{
        "id": 1, "tag_name": "v0.1.0", "draft": False, "prerelease": False,
        "target_commitish": os.environ["FIXTURE_COMMIT"],
        "assets": [{{"id": i, "name": f.name}} for i, f in enumerate(files, 1)],
    }}
    state.write_text("verified published release")
    print(json.dumps([release]))
else:
    raise AssertionError((method, endpoint))
""",
        encoding="utf-8",
    )
    fake_gh.chmod(0o755)
    release_state = tmp_path / "release-state"
    env.update(
        {
            "PATH": os.pathsep.join((str(fake_bin), env.get("PATH", ""))),
            "FIXTURE_COMMIT": commit,
            "FIXTURE_REMOTE": str(remote),
            "FIXTURE_RELEASE_ASSETS": str(assets),
            "FIXTURE_RELEASE_STATE": str(release_state),
        }
    )
    release_push = subprocess.run(
        ["just", "--set", "RELEASE_PYPI", "true", "release-push", "v0.1.0"],
        cwd=proot,
        env=env,
        check=True,
        text=True,
        capture_output=True,
    )
    assert release_state.read_text() == "verified published release"
    assert "PyPI publication is disabled by RELEASE_PYPI" in release_push.stdout
    assert "publish-pypi" not in release_push.stdout
    _run(
        ["git", "--git-dir", str(remote), "show-ref", "--verify", "refs/heads/main"],
        cwd=tmp_path,
        env=env,
    )
    _run(
        ["git", "--git-dir", str(remote), "show-ref", "--verify", "refs/tags/v0.1.0"],
        cwd=tmp_path,
        env=env,
    )


def test_scaffolded_publish_pypi_requires_both_committed_policies(
    bube_test_project: Path,
    tmp_path: Path,
) -> None:
    """Reject false committed policies before GitHub and preserve true publishing."""
    proot = bube_test_project
    env = _project_env(proot)
    _run(["git", "init", "--initial-branch", "main"], cwd=proot, env=env)
    _run(["git", "config", "user.email", "test@example.com"], cwd=proot, env=env)
    _run(["git", "config", "user.name", "Buildben Test"], cwd=proot, env=env)
    _run(["git", "config", "commit.gpgsign", "false"], cwd=proot, env=env)
    _run(["git", "config", "tag.gpgsign", "false"], cwd=proot, env=env)
    _run(["git", "add", "."], cwd=proot, env=env)
    _run(
        ["git", "commit", "-m", "Prepared release with PyPI disabled"],
        cwd=proot,
        env=env,
    )
    _run(["git", "tag", "-a", "v0.1.0", "-m", "Release v0.1.0"], cwd=proot, env=env)

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_gh = fake_bin / "gh"
    fake_gh.write_text(
        "#!/usr/bin/env bash\n"
        'printf \'%s\\n\' "$*" >> "$PUBLISH_PYPI_GH_LOG"\n'
        'case "$1:$2" in\n'
        "  auth:status) exit 0 ;;\n"
        "  release:view)\n"
        '    if [[ "$*" == *"--json isDraft"* ]]; then printf \'false\\n\'; '
        "else exit 90; fi ;;\n"
        "  workflow:run) exit 0 ;;\n"
        "  *) exit 91 ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    fake_gh.chmod(0o755)
    gh_log = tmp_path / "gh.log"
    gh_log.write_text("", encoding="utf-8")
    env["PATH"] = os.pathsep.join([str(fake_bin), env.get("PATH", "")])
    env["PUBLISH_PYPI_GH_LOG"] = str(gh_log)

    disabled = subprocess.run(
        [
            "just",
            "--set",
            "RELEASE_PYPI",
            "true",
            "publish-pypi",
            "v0.1.0",
        ],
        cwd=proot,
        env=env,
        check=False,
        text=True,
        capture_output=True,
    )
    assert disabled.returncode != 0
    assert "current committed justfile" in disabled.stderr
    assert gh_log.read_text(encoding="utf-8") == ""

    justfile = proot / "justfile"
    justfile.write_text(
        justfile.read_text(encoding="utf-8").replace(
            'RELEASE_PYPI := "false"',
            'RELEASE_PYPI := "true"',
            1,
        ),
        encoding="utf-8",
    )
    _run(["git", "add", "justfile"], cwd=proot, env=env)
    _run(["git", "commit", "-m", "Enable committed PyPI policy"], cwd=proot, env=env)
    _run(["git", "branch", "v0.1.0", "HEAD"], cwd=proot, env=env)

    target_disabled = subprocess.run(
        ["just", "publish-pypi", "v0.1.0"],
        cwd=proot,
        env=env,
        check=False,
        text=True,
        capture_output=True,
    )
    assert target_disabled.returncode != 0
    assert "tag v0.1.0's committed justfile" in target_disabled.stderr
    assert gh_log.read_text(encoding="utf-8") == ""

    _run(["git", "tag", "-d", "v0.1.0"], cwd=proot, env=env)
    missing_exact_tag = subprocess.run(
        ["just", "publish-pypi", "v0.1.0"],
        cwd=proot,
        env=env,
        check=False,
        text=True,
        capture_output=True,
    )
    assert missing_exact_tag.returncode != 0
    assert "Could not resolve exact release tag ref refs/tags/v0.1.0" in (
        missing_exact_tag.stderr
    )
    assert gh_log.read_text(encoding="utf-8") == ""

    _run(
        ["git", "tag", "-a", "v0.1.0", "-m", "Release v0.1.0"],
        cwd=proot,
        env=env,
    )
    _run(["just", "publish-pypi", "v0.1.0"], cwd=proot, env=env)
    gh_calls = gh_log.read_text(encoding="utf-8").splitlines()
    assert gh_calls == [
        "auth status",
        "release view v0.1.0 --json isDraft --jq .isDraft",
        "workflow run release.yml --raw-field release_tag=v0.1.0",
    ]


def test_scaffolded_project_includes_docs_scaffold(bube_test_project: Path) -> None:
    """Exercise the generated documentation's own outline and navigation checks."""
    docs = bube_test_project / "docs"
    for filename in (
        "README.md",
        "CONTRIBUTING.md",
        "AGENTS.md",
        "BACKLOG.md",
        ".github/ISSUE_TEMPLATE/work-item.yml",
        ".github/workflows/issue-accept.yml",
        "docs/README.md",
        "docs/Explanations.md",
        "docs/How-To-User-Guides.md",
        "docs/References.md",
        "docs/EXAMPLES.md",
        "docs/Development.md",
    ):
        assert (bube_test_project / filename).is_file()
    issue_template = bube_test_project / ".github/ISSUE_TEMPLATE/work-item.yml"
    form = issue_template.read_text(encoding="utf-8")
    fields = re.split(r"(?m)^  - type: ", form.split("body:\n", 1)[1])[1:]
    assert len(fields) == 3
    for field, (field_id, label) in zip(
        fields,
        [
            ("problem", "Problem"),
            ("expected-outcome", "Expected outcome"),
            ("evidence", "Evidence"),
        ],
        strict=True,
    ):
        assert field.startswith(f"textarea\n    id: {field_id}\n")
        assert f"\n      label: {label}\n" in field
        assert "\n    validations:\n      required: true\n" in field
    assert sorted(path.name for path in issue_template.parent.iterdir()) == [
        "work-item.yml"
    ]
    contributing = (bube_test_project / "CONTRIBUTING.md").read_text(encoding="utf-8")
    view_queries = {
        "Ready": 'is:issue is:open label:accepted -label:Deferred -label:waiting-on-upstream -label:"needs info"',
        "Waiting on upstream": "is:issue is:open label:waiting-on-upstream",
    }
    for label, query in view_queries.items():
        url = contributing.split(f"[{label}](", 1)[1].split(")", 1)[0]
        parsed = urlsplit(url)
        assert parsed.netloc == "github.com"
        assert parsed.path == "/github-user/bube_test_tmp/issues"
        assert parse_qs(parsed.query) == {"q": [query]}
    assert "https://github.com/github-user/bube_test_tmp/issues/NUMBER" in contributing
    setup = (docs / "Development.md").read_text(encoding="utf-8")
    assert "gh label create waiting-on-upstream --repo" in setup
    for prefix, count in (("priority", 3), ("effort", 3), ("type", 8)):
        assert setup.count(f"gh label create '{prefix}/") == count

    backlog = bube_test_project / "BACKLOG.md"
    original_backlog = backlog.read_text(encoding="utf-8")
    classification_example = (
        r"[P2 / E2 \[Bug\] - *Example*](#issue-42)"
        "\n"
        "[Earlier classification](#previous-classification)\n"
        '\n<a id="previous-classification"></a>\n'
        '\n<a id="issue-42"></a>\n'
        "\n## P2 / E2 [Bug] - *Example*\n"
    )
    backlog.write_text(
        original_backlog + "\n" + classification_example, encoding="utf-8"
    )
    ET.parse(docs / "assets" / "docs-reading-map.svg")
    _run(
        [sys.executable, "-m", "pytest", "-q", "tests/test_documentation.py"],
        cwd=bube_test_project,
        env=_project_env(bube_test_project),
    )
    invalid_backlog = classification_example.replace('id="issue-42"', 'id="issue-43"')
    backlog.write_text(original_backlog + "\n" + invalid_backlog, encoding="utf-8")
    with pytest.raises(AssertionError, match="missing anchor #issue-42"):
        _run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "tests/test_documentation.py",
                "-k",
                "BACKLOG",
            ],
            cwd=bube_test_project,
            env=_project_env(bube_test_project),
        )


def test_scaffolded_project_includes_project_neutral_mermaid_templates(
    bube_test_project: Path,
) -> None:
    """Check generated Mermaid assets substitute project names and stay ignored.

    :param bube_test_project: Project generated for this test.
    :return: None.
    """
    assets = bube_test_project / "assets"
    flowchart = (assets / "flowchart.IGNORE.mmd").read_text(encoding="utf-8")
    class_diagram = (assets / "classdiagram.IGNORE.mmd").read_text(encoding="utf-8")
    gitignore = (bube_test_project / ".gitignore").read_text(encoding="utf-8")

    assert "bube_test_tmp" in flowchart
    assert "BubeTestTmp" in class_diagram
    assert "{my_project}" not in flowchart + class_diagram
    assert "{MyProject}" not in flowchart + class_diagram
    assert "Docker" not in flowchart + class_diagram
    assert "LLM" not in flowchart + class_diagram
    assert "*.IGNORE*" in gitignore


@pytest.mark.parametrize(
    ("page", "href"),
    [
        ("README.md", "missing-contributor-guide.md"),
        ("CONTRIBUTING.md", "docs/Development.md#missing-section"),
    ],
)
def test_scaffolded_documentation_rejects_broken_navigation(
    bube_test_project: Path, page: str, href: str
) -> None:
    """Prove generated checks reject missing files and section destinations.

    :param bube_test_project: Disposable generated project.
    :param page: Root document to give a broken link.
    :param href: Missing local destination.
    :return: None.
    """
    path = bube_test_project / page
    with path.open("a", encoding="utf-8") as stream:
        stream.write(f"\n[Missing destination]({href})\n")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "tests/test_documentation.py",
            "-k",
            "documentation_links",
        ],
        cwd=bube_test_project,
        env=_project_env(bube_test_project),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0, result.stdout + result.stderr
    assert href in result.stdout + result.stderr


def test_scaffolded_documentation_ignores_example_links(
    bube_test_project: Path,
) -> None:
    """Allow illustrative broken links in hidden or fenced examples.

    :param bube_test_project: Disposable generated project.
    :return: None.
    """
    path = bube_test_project / "CONTRIBUTING.md"
    with path.open("a", encoding="utf-8") as stream:
        stream.write(
            "\n<!-- [Example](missing-example.md) -->\n"
            "\n```markdown\n[Example](docs/Development.md#missing-section)\n```\n"
        )
    _run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "tests/test_documentation.py",
            "-k",
            "documentation_links",
        ],
        cwd=bube_test_project,
        env=_project_env(bube_test_project),
    )


@pytest.mark.parametrize(
    "title", ["Read saved settings in Python", "Several config sections"]
)
def test_generated_documentation_examples(bube_test_project: Path, title: str) -> None:
    """Run the complete source files printed in the generated Examples page."""
    project = bube_test_project
    examples = (project / "docs" / "EXAMPLES.md").read_text()
    section = examples.split(f"# {title}\n", 1)[1].split("\n# ", 1)[0]
    files = re.findall(
        r"<!-- example-file: ([^\n]+) -->\s*```[^\n]*\n(.*?)^```",
        section,
        re.MULTILINE | re.DOTALL,
    )
    assert files
    for name, code in files:
        path = project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(code)
    _runtime_command(project, "config", "setup", "--yes")
    if title == "Read saved settings in Python":
        _runtime_command(
            project,
            "config",
            "set",
            "app.message",
            "My saved message",
            "--scope",
            "user",
        )
        result = subprocess.run(
            [sys.executable, "read_settings.py"],
            cwd=project,
            env=_project_env(project),
            text=True,
            capture_output=True,
            check=True,
        )
        assert result.stdout.strip() == "My saved message"
    else:
        env = _project_env(project)
        env["BUBE_TEST_TMP_TIMEOUT"] = "10"
        result = subprocess.run(
            [sys.executable, "read_sections.py"],
            cwd=project,
            env=env,
            text=True,
            capture_output=True,
            check=True,
        )
        assert result.stdout.splitlines() == ["Hello from bube_test_tmp", "10"]


def test_scaffolded_project_builds_without_missing_readme_warning(
    bube_test_project: Path,
) -> None:
    """Assert generated package metadata points at an existing README."""
    result = subprocess.run(
        ["uv", "build", "--no-sources"],
        cwd=str(bube_test_project),
        env=_project_env(bube_test_project),
        check=True,
        text=True,
        capture_output=True,
    )
    combined_output = f"{result.stdout}\n{result.stderr}"

    assert "README.md' cannot be found" not in combined_output
    assert "standard file not found" not in combined_output
    dist = bube_test_project / "dist"
    wheels = tuple(dist.glob("*.whl"))
    sdists = tuple(dist.glob("*.tar.gz"))
    assert len(wheels) == len(sdists) == 1
    with zipfile.ZipFile(wheels[0]) as wheel:
        assert not any("bube_test_tmp_distr" in name for name in wheel.namelist())
    with tarfile.open(sdists[0], "r:gz") as source:
        names = {member.name for member in source.getmembers()}
    assert any(
        name.endswith("/src/bube_test_tmp_distr/make_artifacts.py") for name in names
    )
    assert any(name.endswith("/src/bube_test_tmp_distr/actions.py") for name in names)
    assert any(name.endswith("/src/bube_test_tmp/installation.py") for name in names)
    assert not any(
        name.endswith(f"/{helper}")
        for name in names
        for helper in (
            "app-install.py",
            "app-launch.py",
            "app-uninstall.sh",
            "app-uninstall.cmd",
        )
    )


def test_experiment_scaffold_is_minimal_and_runnable(
    bube_test_project: Path,
) -> None:
    """Assert generated experiment files compile and have no stale placeholders."""
    proot = bube_test_project
    env = _project_env(proot)
    _run(
        [sys.executable, "-m", "buildben.cli", "add-experim", "smoke"],
        cwd=proot,
        env=env,
    )

    experiment_root = next((proot / "experiments").glob("*_smoke"))
    python_files = [
        experiment_root / "run.py",
        experiment_root / "scripts" / "exp.py",
        experiment_root / "scripts" / "eval.py",
    ]
    all_generated_text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in [*python_files, experiment_root / "REPORT.md"]
    )

    assert "<" not in all_generated_text
    assert "{experiment" not in all_generated_text
    assert "from bube_test_tmp import env" not in all_generated_text
    assert "import numpy" not in all_generated_text
    assert "import pandas" not in all_generated_text

    for python_file in python_files:
        _run([sys.executable, "-m", "py_compile", str(python_file)], cwd=proot, env=env)
        _run([sys.executable, str(python_file)], cwd=proot, env=env)


def test_env_snapshot_requires_experiment_dir() -> None:
    """Assert missing env-snapshot arguments fail without a traceback."""
    result = subprocess.run(
        [sys.executable, "-m", "buildben.cli", "env-snapshot"],
        cwd=str(Path(__file__).resolve().parents[1]),
        env=os.environ.copy(),
        check=False,
        text=True,
        capture_output=True,
    )

    assert result.returncode != 0
    assert "experiment_dir" in result.stderr
    assert "Traceback" not in result.stderr


def test_env_snapshot_writes_uv_snapshot_outputs(bube_test_project: Path) -> None:
    """Assert env-snapshot writes reproducibility files using uv."""
    proot = bube_test_project
    env = _project_env(proot)

    _run(["uv", "lock"], cwd=proot, env=env)
    _run(["git", "init", "--initial-branch", "main"], cwd=proot, env=env)
    _run(["git", "config", "user.email", "test@example.com"], cwd=proot, env=env)
    _run(["git", "config", "user.name", "Buildben Test"], cwd=proot, env=env)
    _run(["git", "config", "commit.gpgsign", "false"], cwd=proot, env=env)
    _run(["git", "config", "tag.gpgsign", "false"], cwd=proot, env=env)
    _run(["git", "add", "."], cwd=proot, env=env)
    _run(["git", "commit", "-m", "Initial generated project"], cwd=proot, env=env)

    _run(
        [sys.executable, "-m", "buildben.cli", "env-snapshot", "experiments/smoke"],
        cwd=proot,
        env=env,
    )

    snapshot_root = proot / "experiments" / "smoke"
    setup_dir = snapshot_root / "_setup"
    env_text = (snapshot_root / "experiment.env").read_text(encoding="utf-8")

    assert (setup_dir / "requirements.lock").is_file()
    assert any(setup_dir.glob("*.whl"))
    assert any(setup_dir.glob("*.tar.gz"))
    assert "COMMIT_HASH=" in env_text
    assert "LOCK_FILE=experiments/smoke/_setup/requirements.lock" in env_text
