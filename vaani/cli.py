"""Command line interface.

    vaani                 start the app (tray icon + floating voice bar)
    vaani toggle          start/stop voice typing in the running app (bind to a shortcut)
    vaani start | stop | status | settings | quit
    vaani enroll          register your voice from the terminal
    vaani transcribe F    run the whole pipeline on a WAV file (testing)
    vaani download        fetch models ahead of time (for offline use)
    vaani shortcut        set up the keyboard shortcut (GNOME and Budgie)
    vaani dock            pin Vaani to the dock, taskbar or panel
    vaani install         add missing system packages, launcher, icon, dock icon and shortcut
    vaani doctor          diagnose microphone, typing, models and keys
"""

from __future__ import annotations

import argparse
import json
import logging
import logging.handlers
import os
import signal
import sys
import threading
import time
from pathlib import Path

from . import APP_NAME, __version__, config, desktop, dock, ipc, models, osdeps, paths, tuning


def _setup_logging(debug: bool) -> None:
    paths.ensure_dirs()
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    fh = logging.handlers.RotatingFileHandler(paths.log_file(), maxBytes=1_000_000, backupCount=2)
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(fh)
    if debug or sys.stderr.isatty():
        sh = logging.StreamHandler()
        sh.setLevel(logging.DEBUG if debug else logging.WARNING)
        sh.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
        root.addHandler(sh)
    for noisy in ("faster_whisper", "httpx", "httpx2", "urllib3", "huggingface_hub", "anthropic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def _remote(command: str) -> int:
    try:
        reply = ipc.send(command)
    except OSError:
        if command in ("toggle", "start", "settings"):
            # Not running yet: start it (detached) so the shortcut always works.
            import subprocess

            subprocess.Popen([sys.executable, "-m", "vaani", "run", f"--then={command}"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
            print(f"{APP_NAME} was not running; starting it.")
            return 0
        print(f"{APP_NAME} is not running.", file=sys.stderr)
        return 1
    print(reply)
    return 0 if not reply.startswith("error") else 1


def cmd_run(args: argparse.Namespace) -> int:
    _setup_logging(args.debug)
    if ipc.is_running():
        return _remote(args.then or "settings")
    if args.headless:
        return _end(_run_headless(args))
    from .ui.app import run_gui

    return _end(run_gui(then=args.then))


def _end(code: int) -> int:
    """End the program when Vaani has stopped, also while a thread is still loading or
    downloading a model, as on the first start. Python cannot stop such a thread, and
    crashes if native code goes on in it while Python shuts down. So then leave without
    that: everything is saved by now, and the next start goes on with the download."""
    if threading.active_count() > 1:
        logging.getLogger(__name__).info("Ending while busy: %s", ", ".join(t.name for t in threading.enumerate()))
        logging.shutdown()
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)
    return code


def _run_headless(args: argparse.Namespace) -> int:
    """No UI: controlled with `vaani toggle` etc. Useful on servers/minimal WMs."""
    from .engine import Engine, EngineEvents

    class PrintEvents(EngineEvents):
        def state_changed(self, state):
            print(f"[{state.value}]", flush=True)
            if state.value == "listening":
                desktop.notify(f"{APP_NAME}: listening")

        def text_typed(self, text, info):
            print(f"> {text}   ({info['asr']}, grammar: {info['grammar']})", flush=True)

        def notice(self, message, kind="info"):
            if kind != "debug" or args.debug:
                print(f"{kind}: {message}", flush=True)

    engine = Engine(config.load(), PrintEvents())
    stop = threading.Event()

    def handle(cmd: str) -> str:
        return _handle_ipc(engine, cmd, stop.set, lambda: None)

    server = ipc.IPCServer(handle)
    server.start()
    engine.start()
    if args.then:
        handle(args.then)
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    print(f"{APP_NAME} running headless. Use `vaani toggle` to start/stop dictation. Ctrl+C to quit.")
    try:
        while not stop.is_set():
            stop.wait(0.5)
    except KeyboardInterrupt:
        pass
    server.stop()
    engine.shutdown()
    return 0


def _handle_ipc(engine, command: str, quit_fn, settings_fn) -> str:
    cmd = command.strip().lower()
    if cmd == "ping":
        return "pong"
    if cmd == "toggle":
        return engine.toggle().value
    if cmd == "start":
        engine.start_listening()
        return engine.state.value
    if cmd == "stop":
        engine.stop_listening()
        return engine.state.value
    if cmd == "status":
        return json.dumps(engine.status())
    if cmd == "settings":
        settings_fn()
        return "ok"
    if cmd == "reload":
        engine.apply_settings(config.load())
        engine.reload_voice()
        return "ok"
    if cmd == "quit":
        quit_fn()
        return "bye"
    return f"error: unknown command {cmd!r}"


def cmd_enroll(args: argparse.Namespace) -> int:
    _setup_logging(args.debug)

    from . import SAMPLE_RATE, audio, speaker

    print("Voice enrollment: read each sentence aloud after the beep, in your normal voice.")
    print("Use the same microphone and room you usually dictate in.\n")
    s = config.load()
    takes = []
    for i, sentence in enumerate(speaker.ENROLL_PROMPTS, 1):
        input(f"[{i}/{len(speaker.ENROLL_PROMPTS)}] Press Enter, then read:\n    \"{sentence}\"")
        audio.play_sound("start")
        time.sleep(0.25)
        try:
            take = audio.record(args.seconds, s.audio.backend, s.audio.device)
        except RuntimeError as exc:
            print(f"    ✘ microphone error: {exc}\n    Run `vaani doctor --mic` for details.")
            return 1
        audio.play_sound("stop")
        level = audio.rms_db(take)
        print(f"    recorded {len(take) / SAMPLE_RATE:.1f}s, level {level:.0f} dBFS")
        if level < -50:
            print("    ⚠ very quiet: check the microphone in Settings → Sound → Input")
        takes.append(take)
    vp = speaker.SpeakerVerifier().enroll(takes)
    print(f"\nVoice registered ({len(vp.embeddings)} recordings, consistency {vp.consistency():.2f}).")
    if vp.consistency() < 0.5:
        print("⚠ The recordings differ a lot (noise?). Consider enrolling again in a quieter place.")
    if ipc.is_running():
        ipc.send("reload")
    print("Turn on 'Only listen to my voice' in Settings → My Voice.")
    return 0


def cmd_transcribe(args: argparse.Namespace) -> int:
    _setup_logging(args.debug)
    from .engine import process_file

    s = config.load()
    if args.offline:
        s.general.mode = "offline"
    if args.model:
        s.asr.offline_model = args.model
    for f in args.files:
        print(f"== {f}")
        process_file(Path(f), s, on_phrase=lambda row: print(json.dumps(row, ensure_ascii=False)))
    return 0


def cmd_download(args: argparse.Namespace) -> int:
    _setup_logging(args.debug)
    try:
        return _download(args)
    except Exception as exc:  # no internet, disk full, damaged file…: every library has its own errors
        logging.getLogger(__name__).info("Download failed", exc_info=True)  # to the log file only
        print(f"\nDownload failed: {exc}", file=sys.stderr)
        return 1


def _download(args: argparse.Namespace) -> int:
    s = config.load()
    keys = ["vad", "denoise-light"]
    if args.all:
        keys = list(models.MODELS)
    for key in keys:
        spec = models.MODELS[key]
        state = "ok" if models.is_available(key) else "downloading"
        print(f"{spec.title:45s} {spec.size_mb:6.1f} MB  {state}")
        models.ensure(key, _percent())
        print("\r    done ")
    if args.whisper:
        for size in args.whisper:
            _download_whisper(size)
    else:
        _download_speech_models(s, args.measure)
    print("All models ready for offline use.")
    return 0


def _download_speech_models(s: config.Settings, measure: bool) -> None:
    """The models of the settings. "Automatic" starts with the model that runs everywhere, so
    that Vaani works even if a bigger one that suits this computer cannot be downloaded."""
    if s.asr.offline_model == "auto":
        _download_whisper(tuning.FALLBACK_MODEL)
    if measure or tuning.needed(s.asr):
        print("Checking how fast this computer is…")
        result = tuning.measure()
        print(f"    a sentence takes about {result.seconds:.1f} s with {result.threads} CPU threads; "
              f"best model here: '{result.model}'")
    size = tuning.wanted_model(s.asr)
    if size != tuning.usable_model(s.asr):
        print(f"Vaani is ready to use with '{tuning.FALLBACK_MODEL}'. You can stop the next download with "
              f"Ctrl+C;\nVaani then goes on with it in the background.")
    try:
        if size != tuning.FALLBACK_MODEL or s.asr.offline_model != "auto":
            _download_whisper(size)
    except Exception as exc:
        if tuning.usable_model(s.asr) == size:
            raise
        logging.getLogger(__name__).info("Download failed", exc_info=True)
        print(f"\n    could not download it now ({exc}).\n    Vaani works with '{tuning.FALLBACK_MODEL}' "
              f"until then, and tries again by itself when it starts.")
    if s.wake.enabled:
        _download_whisper(s.wake.model)


def _download_whisper(size: str) -> None:
    label = config.WHISPER_MODELS.get(size, size)
    if models.whisper_available(size):
        print(f"Whisper {label}  ok")
        return
    print(f"Whisper {label}  downloading")
    # It runs in threads that Python would wait for, so let Ctrl+C end the program at once.
    # The next download goes on from there.
    before = signal.signal(signal.SIGINT, signal.SIG_DFL)
    try:
        models.ensure_whisper(size, _percent())
    finally:
        signal.signal(signal.SIGINT, before)
    print("\r    done ")


def _percent() -> models.ProgressFn:
    """Shows how far a download is, twice a second at most."""
    last = 0.0

    def progress(done: int, total: int) -> None:
        nonlocal last
        if total and time.monotonic() - last > 0.5:
            last = time.monotonic()
            print(f"\r    {min(100, done * 100 // total):3d}%", end="", flush=True)

    return progress


def cmd_shortcut(args: argparse.Namespace) -> int:
    s = config.load()
    binding = args.binding or s.general.hotkey
    if not desktop.can_set_shortcut():
        if args.remove:
            print("Vaani has not set a keyboard shortcut on this desktop. If you added one by hand, "
                  "remove it in your keyboard settings.")
            return 1
        print(f"Vaani cannot set the shortcut by itself on this desktop "
              f"({desktop.current_desktop() or 'unknown'}). Add it once by hand:")
        print(f"  {desktop.shortcut_help(binding)}")
        return 1
    if args.remove:
        desktop.unregister_shortcut()
        print("Shortcut removed.")
        return 0
    conflicts = desktop.shortcut_conflicts(binding)
    if conflicts and not args.force:
        print(f"{binding} is already used by: {', '.join(conflicts)}")
        print("Choose another with --binding '<Control><Super>v' or add --force.")
        return 1
    desktop.register_shortcut(binding)
    if binding != s.general.hotkey:
        s.general.hotkey = binding
        config.save(s)
    print(f"Shortcut {binding} now runs `vaani toggle`.")
    return 0


def cmd_dock(args: argparse.Namespace) -> int:
    try:
        note = dock.set_pinned(not args.remove)
    except dock.DockError as exc:
        action = "unpin" if args.remove else "pin"
        print(f"Vaani could not {action} itself here ({exc}). You can do it by hand: "
              f"right-click Vaani in the app menu.")
        return 1
    done = f"Removed from the {dock.place()}." if args.remove else f"Pinned to the {dock.place()}."
    print(f"{done} {note}" if note else done)
    return 0


def cmd_install(args: argparse.Namespace) -> int:
    if os.geteuid() == 0 and os.environ.get("SUDO_USER"):
        print("Run `vaani install` without sudo: the launcher and the shortcut are for your own user. "
              "It asks for the password itself if it needs it.", file=sys.stderr)
        return 1
    can_run = args.no_system_packages or osdeps.ensure()
    entry = desktop.install_launcher()
    print(f"Launcher installed: {entry}")
    if not desktop.registered_shortcut():  # prints the steps if this desktop needs it by hand
        cmd_shortcut(argparse.Namespace(binding=None, remove=False, force=False))
    if dock.available() and not dock.was_set():
        cmd_dock(argparse.Namespace(remove=False))
    if args.autostart:
        desktop.set_autostart(True)
        s = config.load()
        s.general.start_on_login = True
        config.save(s)
        print("Vaani will start automatically when you log in.")
    if not can_run:
        print("\nVaani cannot start yet: system packages are missing (see above).")
    return 0 if can_run else 1


def cmd_doctor(args: argparse.Namespace) -> int:
    from . import audio, grammar, speaker, typer

    s = config.load()
    ok = lambda b: "✔" if b else "✘"  # noqa: E731
    print(f"{APP_NAME} {__version__}  (Python {sys.version.split()[0]})")
    print(f"Session: {typer.session_type()} / {os.environ.get('XDG_CURRENT_DESKTOP', '?')}")
    print(f"Running: {ok(ipc.is_running())}")
    gone = osdeps.missing()
    print(f"System packages: {ok(not gone)}"
          + (f" missing: {' '.join(p.name for p in gone)} (run `vaani install`)" if gone else ""))
    print("\nMicrophone")
    print(f"  Sound server: {audio.sound_server() or 'unknown (pactl missing)'}")
    print(f"  pw-record: {ok(audio.PipeWireCapture.available())}   parec: {ok(audio.PulseCapture.available())}   "
          f"PortAudio: {ok(audio.SoundDeviceCapture.available())}")
    try:
        print(f"  → recording with: {audio.resolve_backend(s.audio.backend)}"
              + ("" if s.audio.backend == "auto" else "  (set in Settings → Audio)"))
    except RuntimeError as exc:
        print(f"  ✘ {exc}")
    for dev_id, label in audio.list_input_devices(s.audio.backend):
        mark = "*" if dev_id == s.audio.device else " "
        print(f"  {mark} {label}  [{dev_id}]")
    if args.mic:
        _doctor_mic(s)
    else:
        print("  (run `vaani doctor --mic` to record a 3 s test)")
    print("\nTyping into apps")
    report = typer.backend_report()
    for name, avail in report.items():
        print(f"  {ok(avail)} {name}")
    print(f"  → automatic choice: {typer.auto_backend()}")
    print("\nModels")
    for key, spec in models.MODELS.items():
        print(f"  {ok(models.is_available(key))} {spec.title}")
    for size in dict.fromkeys([tuning.wanted_model(s.asr), s.wake.model]):
        print(f"  {ok(models.whisper_available(size))} Whisper {size}")
    print(f"  {ok(speaker.is_enrolled())} Your voice registered")
    print("\nOnline")
    _url, model, key = s.online_asr_endpoint()
    print(f"  {ok(bool(key))} Online speech ({s.asr.online_provider}: {model or '-'})")
    print(f"  {ok(grammar.claude_configured(s.grammar))} Claude grammar credentials (API key or `ant auth login`)")
    print(f"\nMode: {s.general.mode}   Languages: {', '.join(s.spoken_languages())}   "
          f"Model: {tuning.usable_model(s.asr)}{' (automatic)' if s.asr.offline_model == 'auto' else ''}   "
          f"CPU threads: {tuning.threads(s.asr) or 'default'}")
    print(f"Settings: {paths.config_file()}\nLog: {paths.log_file()}")
    return 0


def _doctor_mic(s: config.Settings) -> None:
    import shutil
    import subprocess

    import numpy as np

    from . import SAMPLE_RATE, audio

    if shutil.which("pactl"):
        try:
            def pactl(*question: str) -> str:
                return subprocess.run(["pactl", *question], capture_output=True, text=True, timeout=5,
                                      check=False).stdout.strip()

            name = pactl("get-default-source")
            muted = pactl("get-source-mute", "@DEFAULT_SOURCE@")
            vol = pactl("get-source-volume", "@DEFAULT_SOURCE@").split("/")
            print(f"  System default input: {name or '?'}")
            print(f"  {muted or 'Mute: ?'}   Volume: {vol[1].strip() if len(vol) > 1 else '?'}")
        except (OSError, subprocess.SubprocessError):
            pass
    target = s.audio.device or "system default"
    backend = s.audio.backend
    print(f"  Recording 3 s from {target} — say something…")
    try:
        take = audio.record(3.0, backend, s.audio.device)
    except Exception as exc:
        print(f"  ✘ Microphone FAILED: {exc}")
        print(f"    Details: {paths.log_file()}")
        return
    secs = len(take) / SAMPLE_RATE
    level = audio.rms_db(take)
    peak = 20 * np.log10(max(float(np.max(np.abs(take))), 1e-9))
    print(f"  ✔ Got {secs:.1f} s of audio   level {level:.0f} dBFS   peak {peak:.0f} dBFS")
    if peak < -80:
        print("  ⚠ Pure silence: the input is muted or the wrong microphone is selected.")
    elif peak < -35:
        print("  ⚠ Very quiet: speak closer or raise the input volume (Settings → Sound → Input).")
    elif peak > -1:
        print("  ⚠ Clipping: lower the input volume.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vaani", description=f"{APP_NAME}: voice typing for Linux")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.add_argument("--debug", action="store_true", help="verbose logging")
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("run", help="start the app (default)")
    p.add_argument("--headless", action="store_true", help="no tray/UI; control via `vaani toggle`")
    p.add_argument("--then", choices=["toggle", "start", "settings"], help=argparse.SUPPRESS)
    p.set_defaults(func=cmd_run)

    for name, help_ in [("toggle", "start/stop voice typing"), ("start", "start voice typing"),
                        ("stop", "stop voice typing"), ("status", "show engine status"),
                        ("settings", "open the Settings window"), ("quit", "quit the running app")]:
        sp = sub.add_parser(name, help=help_)
        sp.set_defaults(func=lambda a, n=name: _remote(n))

    p = sub.add_parser("enroll", help="register your voice (terminal)")
    p.add_argument("--seconds", type=float, default=5.0, help="recording length per sentence")
    p.set_defaults(func=cmd_enroll)

    p = sub.add_parser("transcribe", help="run the pipeline on WAV files")
    p.add_argument("files", nargs="+")
    p.add_argument("--offline", action="store_true", help="force offline mode")
    p.add_argument("--model", help="Whisper size to use, e.g. small")
    p.set_defaults(func=cmd_transcribe)

    p = sub.add_parser("download", help="download models for offline use")
    p.add_argument("--all", action="store_true", help="also speaker, voice isolation and strong denoiser models")
    p.add_argument("--whisper", nargs="*", help="Whisper sizes to fetch (default: configured ones)")
    p.add_argument("--measure", action="store_true",
                   help="check again how fast this computer is, for the automatic choice of the model")
    p.set_defaults(func=cmd_download)

    p = sub.add_parser("shortcut", help="set up the keyboard shortcut (GNOME and Budgie)")
    p.add_argument("--binding", help="e.g. '<Control><Super>h'")
    p.add_argument("--remove", action="store_true")
    p.add_argument("--force", action="store_true", help="even if the keys are used elsewhere")
    p.set_defaults(func=cmd_shortcut)

    p = sub.add_parser("dock", help="pin Vaani to the dock, taskbar or panel")
    p.add_argument("--remove", action="store_true", help="unpin it")
    p.set_defaults(func=cmd_dock)

    p = sub.add_parser("install", help="add missing system packages (asks for your password), launcher, "
                                       "icon, dock icon and shortcut")
    p.add_argument("--autostart", action="store_true", help="also start at login")
    p.add_argument("--no-system-packages", action="store_true", help="do not check or install system packages")
    p.set_defaults(func=cmd_install)

    p = sub.add_parser("doctor", help="check the setup")
    p.add_argument("--mic", action="store_true", help="also record a 3 s microphone test")
    p.set_defaults(func=cmd_doctor)

    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        args = parser.parse_args(["run", *(["--debug"] if args.debug else [])])
    for attr, default in (("debug", False), ("then", None), ("headless", False)):
        if not hasattr(args, attr):
            setattr(args, attr, default)
    return args.func(args)
