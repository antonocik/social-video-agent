from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
from pathlib import Path

from .agent import SocialVideoAgent
from .config import Settings
from .models import VideoScript
from .platforms import build_platforms, parse_targets
from .scriptwriter import Scriptwriter
from .video import ffmpeg_available, render_video
from .video.assets import font_file

log = logging.getLogger(__name__)


def _agent(args: argparse.Namespace) -> SocialVideoAgent:
    return SocialVideoAgent(Settings.from_env())


def cmd_doctor(_: argparse.Namespace) -> int:
    settings = Settings.from_env()
    checks: list[tuple[str, bool, str]] = []

    checks.append(("ffmpeg", ffmpeg_available(), shutil.which("ffmpeg") or "not found"))
    checks.append(("fonts", bool(font_file(True)), font_file(True) or "no TrueType font found"))
    try:
        import edge_tts  # noqa: F401
        checks.append(("edge-tts", True, "installed"))
    except ImportError:
        checks.append(("edge-tts", False, "pip install edge-tts"))
    try:
        import openai  # noqa: F401
        checks.append(("openai sdk", True, "installed"))
    except ImportError:
        checks.append(("openai sdk", False, "optional: pip install '.[llm]'"))

    checks.append(("LLM", settings.llm.configured, settings.llm.model if settings.llm.configured else "template fallback"))
    for platform in build_platforms(settings):
        missing = platform.missing_config()
        checks.append((platform.label, not missing, ", ".join(missing) or "configured"))

    print("Environment check")
    print("-" * 60)
    for name, ok, detail in checks:
        print(f"{'OK ' if ok else 'WARN'}  {name:<14} {detail}")
    print("-" * 60)
    print(f"output dir: {settings.output_dir}")
    print(f"data dir:   {settings.data_dir}")
    return 0 if ffmpeg_available() else 1


def cmd_web(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    settings.ensure_dirs()
    from .web import serve

    serve(
        settings,
        host=args.host,
        port=args.port,
        base_url=args.base_url,
        open_browser=not args.no_browser,
    )
    return 0


def cmd_script(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    script = Scriptwriter(settings).generate(
        args.topic, language=args.language, tone=args.tone,
        target_seconds=args.seconds, extra_context=args.context or "",
    )
    out = Path(args.out) if args.out else settings.output_dir / "script.json"
    script.save(out)
    print(f"Script saved to {out} (via {script.generated_by})")
    print(f"Title: {script.title}")
    for index, scene in enumerate(script.scenes, 1):
        print(f"  {index}. {scene.headline} | {scene.narration[:80]}")
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    script = VideoScript.load(Path(args.script))
    result = render_video(script, settings, out_path=Path(args.out) if args.out else None)
    print(f"Video: {result.video}")
    print(f"Thumbnail: {result.thumbnail}")
    print(f"Duration: {result.duration:.1f}s")
    return 0


def cmd_publish(args: argparse.Namespace) -> int:
    agent = _agent(args)
    script = VideoScript.load(Path(args.script))
    results = agent.publish(
        Path(args.video), script,
        targets=parse_targets(args.targets), dry_run=args.dry_run,
    )
    agent.history.record(
        script=script, video=Path(args.video), results=results, dry_run=args.dry_run
    )
    failed = 0
    for result in results:
        if result.ok:
            print(f"[OK ] {result.platform}: {result.detail} {result.url or ''}".rstrip())
        else:
            failed += 1
            print(f"[ERR] {result.platform}: {result.detail}")
    return 1 if failed else 0


def cmd_produce(args: argparse.Namespace) -> int:
    agent = _agent(args)
    script = VideoScript.load(Path(args.script_file)) if args.script_file else None
    summary = agent.produce(
        args.topic,
        targets=parse_targets(args.targets),
        publish=not args.no_publish,
        dry_run=args.dry_run,
        target_seconds=args.seconds,
        tone=args.tone,
        language=args.language,
        script=script,
        context=args.context or "",
        out_path=Path(args.out) if args.out else None,
    )
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    else:
        print("\nSummary")
        print(f"  video:     {summary['video']}")
        print(f"  thumbnail: {summary['thumbnail']}")
        print(f"  duration:  {summary['duration_seconds']:.1f}s")
    return 0 if all(result["ok"] for result in summary["results"]) else 1


def cmd_agent(args: argparse.Namespace) -> int:
    agent = _agent(args)
    print(agent.run(args.goal, max_steps=args.max_steps, dry_run=args.dry_run))
    return 0


def cmd_history(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    entries = SocialVideoAgent(settings).history.entries(limit=args.limit)
    if not entries:
        print("No publishes yet.")
        return 0
    for entry in entries:
        platforms = ", ".join(
            f"{item['platform']}={'ok' if item['ok'] else 'fail'}" for item in entry.get("results", [])
        ) or "no publish"
        print(f"{entry['timestamp']}  {entry['title'][:48]:<48} {platforms}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sva", description="Create short-form social videos and publish them automatically."
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    doctor = sub.add_parser("doctor", help="Check ffmpeg, fonts, LLM and platform credentials")
    doctor.set_defaults(func=cmd_doctor)

    web = sub.add_parser("web", help="Open the one-click social account connection dashboard")
    web.add_argument("--host", default="127.0.0.1")
    web.add_argument("--port", type=int, default=8000)
    web.add_argument("--base-url", default="", help="Public URL when using an HTTPS tunnel")
    web.add_argument("--no-browser", action="store_true")
    web.set_defaults(func=cmd_web)

    script = sub.add_parser("script", help="Generate a video script")
    script.add_argument("--topic", required=True)
    script.add_argument("--tone", default="informatif dan santai")
    script.add_argument("--language", default="id")
    script.add_argument("--seconds", type=int, default=40)
    script.add_argument("--context", default="")
    script.add_argument("--out")
    script.set_defaults(func=cmd_script)

    render = sub.add_parser("render", help="Render a script JSON into an MP4")
    render.add_argument("--script", required=True)
    render.add_argument("--out")
    render.set_defaults(func=cmd_render)

    publish = sub.add_parser("publish", help="Publish an existing video")
    publish.add_argument("--video", required=True)
    publish.add_argument("--script", required=True)
    publish.add_argument("--targets", default="all")
    publish.add_argument("--dry-run", action="store_true")
    publish.set_defaults(func=cmd_publish)

    produce = sub.add_parser("produce", help="Script + render + publish in one go")
    produce.add_argument("--topic", required=True)
    produce.add_argument("--script-file")
    produce.add_argument("--targets", default="all")
    produce.add_argument("--seconds", type=int, default=40)
    produce.add_argument("--tone", default="informatif dan santai")
    produce.add_argument("--language", default="id")
    produce.add_argument("--context", default="")
    produce.add_argument("--out")
    produce.add_argument("--no-publish", action="store_true")
    produce.add_argument("--dry-run", action="store_true")
    produce.add_argument("--json", action="store_true")
    produce.set_defaults(func=cmd_produce)

    agent = sub.add_parser("agent", help="Run the tool-calling agent on a free-form goal")
    agent.add_argument("--goal", required=True)
    agent.add_argument("--max-steps", type=int, default=12)
    agent.add_argument("--dry-run", action="store_true")
    agent.set_defaults(func=cmd_agent)

    history = sub.add_parser("history", help="Show recent publishes")
    history.add_argument("--limit", type=int, default=10)
    history.set_defaults(func=cmd_history)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
