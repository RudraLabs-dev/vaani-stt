"""scripts/install.sh (its check before the installation), scripts/uninstall.sh, and upload_to_ppa.sh and
build_on_copr.sh in .github/scripts.

They run in an empty home directory, and the system tools they ask are replaced by fakes.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
pytestmark = pytest.mark.skipif(not shutil.which("bash") or os.name != "posix", reason="needs bash")

@pytest.fixture
def run(tmp_path):
    """Runs a script. tools: {program: shell code} goes before the real programs of this system."""
    home, tools_dir = tmp_path / "home", tmp_path / "tools"
    home.mkdir()
    tools_dir.mkdir()

    def script(name, *args, tools=None, **env):
        for tool, code in (tools or {}).items():
            file = tools_dir / tool
            file.write_text(f"#!/bin/sh\n{code}\n")
            file.chmod(0o755)
        return subprocess.run(["bash", str(SCRIPTS / name), *args], capture_output=True, text=True, timeout=60,
                              check=False, env={"HOME": str(home), "PATH": f"{tools_dir}:/usr/bin:/bin", **env})

    script.home = home
    return script


def system(machine="x86_64", python="exit 0", free=5000, packages=0, apt=True):
    """A computer as the installer sees it; by default one on which nothing is missing.
    packages: the exit code of vaani.osdeps, which has its own tests."""
    tools = {
        "uname": f'[ "$1" = -m ] && echo {machine} || echo Linux',
        "python3": f"""[ "$1" = -V ] && echo "Python 3.12.3" && exit 0
case "$*" in *vaani.osdeps*) echo "osdeps:$*"; exit {packages};; esac
{python}""",
        "dpkg": "exit 1",  # "is this Ubuntu older than 22.04?" no
        "df": f"echo header; echo '/dev/sda1 1 1 {free} 1% /'",
        "sudo": 'echo "sudo:$*"; exit 1',  # the password was wrong
    }
    return {**tools, "apt-get": "exit 1"} if apt else tools


@pytest.fixture
def check(run):
    def run_check(tools, **env):
        done = run("install.sh", "--check", tools=tools, **env)
        assert not list(run.home.iterdir())  # the check never changes anything
        return done

    return run_check


def test_check_passes_when_nothing_is_missing(check):
    done = check(system())
    assert done.returncode == 0, done.stderr + done.stdout
    assert "This system can run Vaani." in done.stdout and "✘" not in done.stdout


@pytest.mark.parametrize("changed, reason", [
    ({"machine": "i686"}, "64-bit"),
    ({"free": 900}, "1.5 GB"),
    ({"python": "exit 1"}, "Python 3.10 or newer"),
])
def test_check_says_why_it_stops(check, changed, reason):
    done = check(system(**changed))
    assert done.returncode == 1 and reason in done.stdout + done.stderr
    assert "Nothing was installed" in done.stderr


def test_check_only_looks_at_the_system_packages(check):
    done = check(system(packages=1))
    assert done.returncode == 1 and "This system can run Vaani" not in done.stdout
    assert "osdeps:" in done.stdout and "--install" not in done.stdout and "sudo:" not in done.stdout


@pytest.mark.skipif(os.name == "posix" and os.geteuid() == 0, reason="root needs no sudo")
def test_install_adds_python_with_sudo(run):
    done = run("install.sh", tools=system(python='case "$*" in *"import venv"*) exit 1;; esac'))
    assert "sudo:sh -c apt-get update; " in done.stdout and "install -y python3-venv" in done.stdout
    assert done.returncode == 1 and "sudo apt install -y python3-venv" in done.stderr  # the password was wrong
    assert not list(run.home.iterdir())


@pytest.mark.skipif(shutil.which("apt-get", path="/usr/bin:/bin") is not None, reason="this system has apt")
def test_install_stops_where_it_cannot_add_the_packages(run):
    done = run("install.sh", tools=system(packages=1, apt=False))
    assert done.returncode == 1 and "Nothing was installed" in done.stderr
    assert not list(run.home.iterdir())


def test_install_refuses_an_unknown_option(run):
    done = run("install.sh", "--chek")
    assert done.returncode == 1 and "--chek" in done.stderr and not list(run.home.iterdir())


@pytest.fixture
def installed(run):
    """Files of an installation, with a `vaani` command that writes down how it was called."""
    share, conf = run.home / ".local/share", run.home / ".config"
    for file in (share / "vaani/venv/bin/python", share / "vaani/models/vad.onnx", share / "vaani/dock_pinned",
                 share / "applications/vaani.desktop", share / "applications/other.desktop",
                 share / "icons/hicolor/scalable/apps/vaani.svg", conf / "autostart/vaani.desktop",
                 conf / "vaani/settings.json", run.home / ".local/state/vaani/vaani.log"):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("x")
    command = run.home / ".local/bin/vaani"
    command.parent.mkdir(parents=True)
    command.write_text('#!/bin/sh\necho "$*" >>"$HOME/calls"\n')
    command.chmod(0o755)
    return run


def files(run):
    return {str(f.relative_to(run.home)) for f in run.home.rglob("*") if f.is_file()} - {"calls"}


def test_uninstall_keeps_settings_and_models(installed):
    done = installed("uninstall.sh")  # ~/.local/bin is not in PATH here
    assert done.returncode == 0, done.stderr
    assert (installed.home / "calls").read_text().splitlines() == ["quit", "shortcut --remove", "dock --remove"]
    assert files(installed) == {".local/share/vaani/models/vad.onnx", ".local/share/applications/other.desktop",
                                ".config/vaani/settings.json", ".local/state/vaani/vaani.log"}


def test_purge_deletes_everything_of_vaani(installed):
    assert installed("uninstall.sh", "--purge").returncode == 0
    assert files(installed) == {".local/share/applications/other.desktop"}


def test_uninstall_refuses_an_unknown_option_before_it_removes_anything(installed):
    before = files(installed)
    done = installed("uninstall.sh", "--purg")
    assert done.returncode == 1 and "Nothing was removed" in done.stderr
    assert files(installed) == before and not (installed.home / "calls").exists()


# --- .github/scripts/upload_to_ppa.sh ---

@pytest.fixture
def upload(run, tmp_path):
    """Sends a release for two Ubuntu series. refused: how many uploads Launchpad refuses first. there: a version
    that the PPA already has. Returns the result, and the uploads and pauses in their order."""
    script = SCRIPTS.parent / ".github/scripts/upload_to_ppa.sh"
    if not script.exists() or not shutil.which("jq", path="/usr/bin:/bin"):
        pytest.skip("needs the repository and jq")
    for series in ("jammy", "noble"):
        changes = tmp_path / "ubuntu" / series / "vaani-stt_source.changes"
        changes.parent.mkdir(parents=True)
        changes.write_text(f"Version: 1.0~{series}\n")

    def send(refused=0, there="nothing"):
        done = run(script, str(tmp_path / "ubuntu"), PPA_GPG_PRIVATE_KEY="key", PPA_GPG_PASSPHRASE="password", tools={
            "gpg": "echo fpr:::::::::KEY:",
            "gpgconf": "",
            "debsign": "",
            # Without no-cache, Launchpad can answer as before the last upload.
            "curl": f"""case "$*" in *no-cache*version={there}) echo '{{"entries": [{{}}]}}';;
                *) echo '{{"entries": []}}';; esac""",
            "dput": f"""sed -n 's/^Version:/upload/p' "$2" >>"$HOME/calls"
                [ "$(grep -c upload "$HOME/calls")" -gt {refused} ]""",
            "sleep": 'echo "sleep $1" >>"$HOME/calls"',
        })
        return done, (run.home / "calls").read_text().splitlines()

    return send


def test_a_refused_upload_is_tried_again_after_a_pause(upload):
    done, calls = upload(refused=2)
    assert done.returncode == 0, done.stderr
    assert [call.split()[0] for call in calls] == ["upload", "sleep", "upload", "sleep", "upload", "upload"]
    assert calls[-2:] == ["upload 1.0~jammy", "upload 1.0~noble"]


def test_the_upload_fails_when_every_attempt_is_refused(upload):
    done, calls = upload(refused=100)
    assert done.returncode != 0
    assert calls.count("upload 1.0~jammy") == 5 and "upload 1.0~noble" not in calls


def test_a_version_that_the_ppa_has_is_not_sent_again(upload):
    done, calls = upload(there="1.0~jammy")
    assert done.returncode == 0, done.stderr
    assert calls == ["upload 1.0~noble"]


# --- .github/scripts/build_on_copr.sh ---

@pytest.fixture
def copr(run):
    """Has COPR build version 1.0. It has built 0.9 before, as number 7. states: of the new build, each time that
    the script asks. Returns the result, what was sent to the webhook, and the pauses."""
    script = SCRIPTS.parent / ".github/scripts/build_on_copr.sh"
    if not script.exists() or not shutil.which("jq", path="/usr/bin:/bin"):
        pytest.skip("needs the repository and jq")

    def release(states=("succeeded",), built="1.0-1", before="0.9-1", starts=True, args=("1.0",)):
        (run.home / "states").write_text("".join(f"{state}\n" for state in states))
        old = f'{{"id": 7, "source_package": {{"version": "{before}"}}}}' if before else "null"
        new = '{"id": 8, "source_package": {"version": null}}'
        version = f'\\"{built}\\"' if built else "null"
        done = run(script, *args, COPR_WEBHOOK="https://copr.test/webhook", tools={
            "curl": f"""for last; do :; done
                case "$last" in
                */webhook) {'touch "$HOME/started";' if starts else ''} echo "send $*" >>"$HOME/calls";;
                */package*) latest='{old}'; [ -e "$HOME/started" ] && latest='{new}'
                    echo "{{\\"builds\\": {{\\"latest\\": $latest, \\"latest_succeeded\\": "'{old}'"}}}}";;
                */build/8) state="$(head -n 1 "$HOME/states")"; sed -i 1d "$HOME/states"
                    echo "{{\\"state\\": \\"$state\\", \\"source_package\\": {{\\"version\\": {version}}}}}";;
                *) exit 22;; esac""",
            "sleep": 'echo "sleep $1" >>"$HOME/calls"',
        })
        calls = run.home / "calls"
        return done, calls.read_text().splitlines() if calls.exists() else []

    return release


def test_copr_builds_a_release_and_the_script_waits_for_it(copr):
    done, calls = copr(states=["importing", "running", "succeeded"])
    assert done.returncode == 0, done.stderr + done.stdout
    assert "--data 1.0 1 " in calls[0] and calls[1:] == ["sleep 60", "sleep 60"]


def test_the_first_build_on_copr_and_a_second_package_of_a_version(copr):
    done, calls = copr(before=None, built="1.0-2.fc45", args=("1.0", "2"))
    assert done.returncode == 0, done.stderr + done.stdout
    assert "--data 1.0 2 " in calls[0]


@pytest.mark.parametrize("changed", [{"states": ["running", "failed"]}, {"built": "0.9-1"},
                                     {"states": ["pending"] * 60, "built": "0.9-1"}])
def test_the_release_job_fails_when_copr_did_not_build_that_version(copr, changed):
    done, _ = copr(**changed)
    assert done.returncode == 1 and "coprs/build/8/" in done.stdout


@pytest.mark.parametrize("built", ["1.0-1", None])  # None: COPR does not even have the sources yet
def test_a_long_queue_on_copr_does_not_hold_up_the_release(copr, built):
    done, calls = copr(states=["pending"] * 60, built=built)
    assert done.returncode == 0 and "::warning::" in done.stdout and "coprs/build/8/" in done.stdout
    assert calls.count("sleep 60") == 60


def test_the_release_job_fails_when_copr_starts_no_build(copr):
    done, calls = copr(starts=False)
    assert done.returncode == 1 and "did not start a build" in done.stdout
    assert calls.count("sleep 15") == 20


def test_a_version_that_copr_has_is_not_built_again(copr):
    done, calls = copr(before="1.0-1")
    assert done.returncode == 0 and not calls, done.stderr
