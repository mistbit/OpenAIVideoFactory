"""Produce one local news edition with a traceable frame and consistent voice for every item."""

import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

from editorial import save_json
from hexnews import ROOT, write_script
from program_audio import edition_variants, load_program
from job_progress import report, stage

MODEL = "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit"
REVISION = "e7dd0585652209fa0d7783659aad4e8a324de11c"
EN_MODEL = "mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit"
EN_REVISION = "41d3337e8b7f2843a75841595fc14e4b9a7a4b96"
EN_DAILY_INSTRUCT = (
    "Clear, engaging American tech news anchor, natural conversational pace, crisp articulation."
)
EN_CLIP_INSTRUCT = (
    "Energetic, crisp American tech creator presenting breaking AI news, natural conversational cadence."
)
REF_TEXT = (
    "最近在看机票吗？你可以让谷歌的助手帮你盯着价格。等票价降到预算以内，它就会提醒你。"
)
DEFAULT_CAPTURE_SKIP_HOSTS = ("weixin.sogou.com",)
_TTS_ENGINE = None
_TTS_ENGINE_KIND = None


def playwright_env(project_root=ROOT, *, cwd=None):
    """Build subprocess env confining Playwright CLI caches & daemon state under project_root/.cache."""
    env = os.environ.copy()
    cache = Path(project_root).resolve() / ".cache"
    pw_home = Path(env.get("FACTORY_PW_HOME") or (cache / "pw-home"))
    ms_pw = Path(env.get("PLAYWRIGHT_BROWSERS_PATH") or (cache / "ms-playwright"))
    daemon = Path(env.get("PWTEST_DAEMON_SESSION_DIR") or (ms_pw / "daemon"))
    profiles = Path(env.get("PWMCP_PROFILES_DIR_FOR_TEST") or (ms_pw / "profiles"))
    tmp = Path(env.get("TMPDIR") or (cache / "tmp"))
    for d in (pw_home / "Library" / "Caches", ms_pw, daemon, profiles, tmp):
        d.mkdir(parents=True, exist_ok=True)
    env["HOME"] = str(pw_home)
    env["TMPDIR"] = str(tmp)
    env["PLAYWRIGHT_BROWSERS_PATH"] = str(ms_pw)
    env["PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD"] = "1"
    env["PWTEST_DAEMON_SESSION_DIR"] = str(daemon)
    env["PLAYWRIGHT_CLI_INSTALLATION_FOR_TEST"] = str(ms_pw)
    env["PWMCP_PROFILES_DIR_FOR_TEST"] = str(profiles)
    # Playwright includes the directory in the Unix socket's 103-byte path limit.
    env.setdefault(
        "PWTEST_SOCKETS_DIR", os.path.relpath(cache / "pw-sockets", Path(cwd or project_root).resolve())
    )
    return env


def resolve_cached_hf_model(
    repo_id: str,
    required_files: tuple[str, ...] = ("model.safetensors",),
    *,
    revision: str | None = None,
) -> str | None:
    """Locate an already-cached HF model snapshot in active HF_HUB_CACHE or read-only ~/.cache."""
    from huggingface_hub import try_to_load_from_cache

    candidates: list[str | None] = [None]
    home_hub = Path.home() / ".cache" / "huggingface" / "hub"
    if home_hub.is_dir():
        candidates.append(str(home_hub))
    for cache_dir in candidates:
        found = [
            try_to_load_from_cache(
                repo_id, filename, revision=revision, cache_dir=cache_dir
            )
            for filename in required_files
        ]
        if all(isinstance(p, str) and Path(p).is_file() for p in found):
            return str(Path(found[0]).parent)
    return None


def _load_anchor_engine(lang: str = "zh"):
    global _TTS_ENGINE, _TTS_ENGINE_KIND
    target = "en" if lang == "en" else "zh"
    if _TTS_ENGINE is not None and _TTS_ENGINE_KIND != target:
        release_anchor_model()
    if _TTS_ENGINE is None:
        from huggingface_hub import snapshot_download
        from mlx_audio.tts.utils import load_model

        if target == "en":
            location = resolve_cached_hf_model(
                EN_MODEL,
                ("model.safetensors", "speech_tokenizer/model.safetensors"),
                revision=EN_REVISION,
            ) or snapshot_download(EN_MODEL, revision=EN_REVISION)
            _TTS_ENGINE = load_model(location)
        else:
            location = resolve_cached_hf_model(
                MODEL,
                ("model.safetensors", "speech_tokenizer/model.safetensors"),
                revision=REVISION,
            )
            if not location:
                try:
                    location = snapshot_download(
                        MODEL, revision=REVISION, local_files_only=True
                    )
                except FileNotFoundError:
                    location = snapshot_download(MODEL, revision=REVISION)
            _TTS_ENGINE = load_model(location)
        _TTS_ENGINE_KIND = target
    return _TTS_ENGINE


def release_anchor_model():
    """Release the cached Qwen3-TTS model from unified memory if loaded."""
    global _TTS_ENGINE, _TTS_ENGINE_KIND
    if _TTS_ENGINE is not None:
        _TTS_ENGINE = None
        _TTS_ENGINE_KIND = None
        try:
            import mlx.core as mx

            mx.clear_cache()
        except Exception:
            pass


def tts_spoken_text(text: str, lang: str = "zh") -> str:
    """Normalize subtle TTS pronunciation traps while keeping display subtitles untouched."""
    s = (text or "").strip()
    if not s:
        return s
    # Strip diacritics on Latin letters (e.g. Alpöge -> Alpoge) without touching CJK.
    out = []
    for ch in s:
        if ord(ch) > 127 and unicodedata.category(ch).startswith("L") and "LATIN" in unicodedata.name(ch, ""):
            decomposed = unicodedata.normalize("NFKD", ch)
            out.append("".join(c for c in decomposed if not unicodedata.combining(c)))
        else:
            out.append(ch)
    s = "".join(out)
    if lang == "en":
        s = re.sub(r"\s*—\s*", ", ", s)
        s = re.sub(r"\s*–\s*", " to ", s)
        s = re.sub(r"([A-Za-z])[:/_]([A-Za-z0-9])", r"\1 \2", s)
        s = re.sub(r"\s{2,}", " ", s).strip()
        return s
    # Deduplicate bilingual brand stutters like 小米Xiaomi-...
    s = re.sub(r"小米\s*Xiaomi[-_\s]*", "小米 ", s, flags=re.I)
    # Make storage / colon / hyphen technical tokens natural for Chinese TTS.
    s = re.sub(r"百\s*GB(?![A-Za-z])", "上百G", s, flags=re.I)
    s = re.sub(r"(\d+(?:\.\d+)?)\s*GB(?![A-Za-z])", r"\1 G", s, flags=re.I)
    s = re.sub(r"(\d+(?:\.\d+)?)\s*TB(?![A-Za-z])", r"\1 T", s, flags=re.I)
    s = re.sub(r"([A-Za-z])[:/_]([A-Za-z0-9])", r"\1 \2", s)
    s = re.sub(r"([A-Za-z0-9])-([A-Za-z])", r"\1 \2", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    return s


def voice_cache_name(
    text: str, *, lang: str = "zh", voice: str | None = None, style: str = "daily"
) -> str:
    if lang == "en":
        speaker = (voice or "Ryan").strip() or "Ryan"
        instruct = EN_CLIP_INSTRUCT if style == "clip" else EN_DAILY_INSTRUCT
        spoken = tts_spoken_text(text, lang="en")
        key = "|".join(("qwen3-en-v1", EN_REVISION, speaker, instruct, spoken))
        return hashlib.sha256(key.encode()).hexdigest() + ".wav"
    spoken = tts_spoken_text(text, lang="zh")
    ref_hash = hashlib.sha256((ROOT / "assets/serena-reference.wav").read_bytes()).hexdigest()
    # Keep identical hash when text needs no pronunciation cleanup so existing WAV cache stays 100% warm.
    key = "|".join(("serena-v1", REVISION, ref_hash, REF_TEXT, spoken))
    return hashlib.sha256(key.encode()).hexdigest() + ".wav"


@stage("voice")
def anchor_audio(
    lines,
    cache,
    *,
    force: bool = False,
    lang: str = "zh",
    voice: str | None = None,
):
    import mlx.core as mx
    from open_vivid_dub.providers.dubbers import write_pcm16_wav

    is_en = lang == "en"
    speaker = (voice or "Ryan").strip() or "Ryan"
    ref = ROOT / "assets/serena-reference.wav"
    cache.mkdir(parents=True, exist_ok=True)
    engine = None
    files = []
    reused = 0
    lines = list(lines)
    report("voice", done=0, total=len(lines))
    for n, text in enumerate(lines, 1):
        spoken = tts_spoken_text(text, lang=lang)
        dest = cache / voice_cache_name(text, lang=lang, voice=speaker)
        if force or not dest.exists():
            if engine is None:
                engine = _load_anchor_engine(lang)
            # Deterministic per-line seed variation keeps takes reproducible while avoiding identical openings.
            seed = 31 + (int(hashlib.sha256(spoken.encode()).hexdigest()[:4], 16) % 97)
            mx.random.seed(seed)
            pieces = []
            if is_en:
                gen = engine.generate(
                    text=spoken,
                    voice=speaker,
                    instruct=EN_DAILY_INSTRUCT,
                    lang_code="english",
                    temperature=0.68,
                    top_p=0.9,
                    top_k=40,
                    repetition_penalty=1.08,
                    max_tokens=min(1800, max(240, 3 * len(spoken))),
                    split_pattern="",
                    verbose=False,
                )
            else:
                gen = engine.generate(
                    text=spoken,
                    ref_audio=str(ref),
                    ref_text=REF_TEXT,
                    lang_code="chinese",
                    temperature=0.68,
                    top_p=0.9,
                    top_k=40,
                    repetition_penalty=1.08,
                    max_tokens=min(1600, max(160, 7 * len(spoken))),
                    split_pattern="",
                    verbose=False,
                )
            for item in gen:
                rate = int(item.sample_rate)
                pieces.append(np.asarray(item.audio, dtype=np.float32).reshape(-1))
            if not pieces:
                raise RuntimeError(f"第 {n} 段没有生成语音")
            audio = np.concatenate(pieces)
            active = np.flatnonzero(np.abs(audio) > 0.006)
            if not np.isfinite(audio).all() or not active.size:
                raise RuntimeError(f"第 {n} 段音频异常")
            audio = audio[
                max(0, active[0] - int(rate * 0.055)) : active[-1]
                + int(rate * 0.12)
                + 1
            ].copy()
            if len(audio) < rate * 0.5:
                raise RuntimeError(f"第 {n} 段音频过短")
            fade = min(int(rate * 0.006), len(audio) // 2)
            audio[:fade] *= np.linspace(0, 1, fade)
            audio[-fade:] *= np.linspace(1, 0, fade)
            with tempfile.TemporaryDirectory(dir=cache) as tmp:
                wav = Path(tmp) / "take.wav"
                write_pcm16_wav(wav, audio, rate)
                wav.replace(dest)
            mx.clear_cache()
            label_voice = f"{speaker} [EN]" if is_en else "Serena"
            print(
                f"  {label_voice} 连续播报 {n}/{len(lines)} · {len(audio) / rate:.1f} 秒",
                flush=True,
            )
        else:
            reused += 1
        files.append(dest)
        report("voice", done=n, total=len(lines), reused=reused)
    return files


@stage("evidence")
def screenshots(brief, folder):
    manifest = folder / "evidence.json"
    proof = folder / "screens"
    proof.mkdir(exist_ok=True)
    capture_code = (ROOT / "hex_evidence.cjs").read_text()
    version = hashlib.sha256(capture_code.encode()).hexdigest()[:16]
    previous = {}

    def valid(rows):
        if [r["id"] for r in rows] != [s.id for s in brief.stories]:
            return False
        for r in rows:
            image = folder / r["file"]
            if not image.is_file() or not (proof / (r["id"] + "-digest.png")).is_file():
                return False
            if hashlib.sha256(image.read_bytes()).hexdigest() != r["sha256"]:
                return False
        return True

    if manifest.exists():
        rows = json.loads(manifest.read_bytes())
        if valid(rows):
            previous = {r["id"]: r for r in rows}
            if all(r.get("capture_version") == version for r in rows):
                report("evidence",done=len(rows),total=len(rows),reused=len(rows))
                return rows
    report("evidence",done=0,total=len(brief.stories))
    extra_skip = [
        h.strip().lower()
        for h in os.getenv("FACTORY_CAPTURE_SKIP_HOSTS", "").split(",")
        if h.strip()
    ]
    skip_hosts = list(dict.fromkeys([*DEFAULT_CAPTURE_SKIP_HOSTS, *extra_skip]))
    try:
        timeout_ms = max(3000, int(os.getenv("FACTORY_CAPTURE_TIMEOUT_MS", "12000")))
    except ValueError:
        timeout_ms = 12000
    spec = {
        "snapshot": (folder / "issue.html").as_uri(),
        "issue": str(brief.digest_url),
        "skipHosts": skip_hosts,
        "timeoutMs": timeout_ms,
        "items": [
            {
                "id": s.id,
                "topic": s.topic,
                "url": str(s.url),
                "fallback": str(proof / (s.id + "-digest.png")),
                "original": str(proof / (s.id + "-source.png")),
            }
            for s in brief.stories
        ],
    }
    cli = (
        ["playwright-cli"]
        if shutil.which("playwright-cli")
        else ["npx", "--yes", "--package", "@playwright/cli", "playwright-cli"]
    )
    cli.append("--session=hx" + str(os.getpid()))
    pw_env = playwright_env(cwd=folder)

    def run(*args, timeout=240):
        cmd = subprocess.run(
            [*cli, *args],
            check=False,
            cwd=folder,
            env=pw_env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if cmd.returncode or "### Error" in cmd.stdout:
            raise RuntimeError((cmd.stdout + cmd.stderr)[-3200:])
        return cmd.stdout

    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        js = Path(tmp) / "capture.js"
        js.write_text(
            capture_code.replace(
                "const spec = SPEC;",
                "const spec = " + json.dumps(spec, ensure_ascii=False) + ";",
            )
        )
        try:
            run("open", "about:blank", "--browser", "chrome", timeout=70)
            result = run(
                "run-code",
                "--filename",
                str(js),
                timeout=max(180, 20 * len(brief.stories)),
            )
        finally:
            with contextlib.suppress(subprocess.TimeoutExpired):
                subprocess.run(
                    [*cli, "close"],
                    check=False,
                    cwd=folder,
                    env=pw_env,
                    capture_output=True,
                    timeout=20,
                )
    if "### Result" not in result:
        raise RuntimeError("浏览器未返回截图清单")
    rows, _ = json.JSONDecoder().raw_decode(result.split("### Result", 1)[1].lstrip())
    for index, row in enumerate(rows):
        old = previous.get(row["id"])
        if old and old["type"] != "日报转述" and row["type"] == "日报转述":
            row = rows[index] = {**old, "file": str(folder / old["file"])}
        p = Path(row["file"])
        with Image.open(p) as im:
            im.verify()
        row["file"] = str(p.relative_to(folder))
        row["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
        row["capture_version"] = version
    if not valid(rows):
        raise ValueError("截图未覆盖全部条目")
    save_json(manifest, rows)
    report("evidence",done=len(rows),total=len(rows))
    print(
        f"已截图 {len(rows)} 条 · {dict(Counter(r['type'] for r in rows))}", flush=True
    )
    return rows


def watch_page(brief, folder, chapters, evidence, *, lang: str = "zh"):
    from html import escape

    is_en = lang == "en"
    rows = []
    sources = {s.id: (s, record) for s, record in zip(brief.stories, evidence, strict=True)}
    for chapter in chapters:
        start = chapter["start"]
        minute, second = divmod(int(start), 60)
        if chapter.get("kind", "story") != "story":
            rows.append(
                f'<li><button type="button" data-start="{start}">{minute:02}:{second:02}</button><strong>{escape(chapter["title"])}</strong></li>'
            )
            continue
        story, record = sources[chapter["id"]]
        original = escape(str(story.url), quote=True)
        captured = escape(record["url"], quote=True)
        image = escape(record["file"], quote=True)
        if is_en:
            rows.append(
                f'<li><button type="button" data-start="{start}">{minute:02}:{second:02}</button>'
                f"<div><strong>{escape(chapter['title'])}</strong><small>{escape(chapter.get('section') or story.section)} · "
                f'<a href="{original}">Cited link</a> · <a href="{captured}">Source</a> · <a href="{image}">Screenshot</a>'
                "</small></div></li>"
            )
        else:
            rows.append(
                f'<li><button type="button" data-start="{start}">{minute:02}:{second:02}</button>'
                f"<div><strong>{escape(chapter['title'])}</strong><small>{escape(story.section)} · "
                f'<a href="{original}">日报所引链接</a> · <a href="{captured}">{escape(record["type"])}</a> · <a href="{image}">查看截图</a>'
                "</small></div></li>"
            )
    html_lang = "en" if is_en else "zh-CN"
    page_title = "AI Daily · Watch Replay" if is_en else "AI 快讯 · 本期回看"
    heading = f"{brief.date} AI Daily Briefing" if is_en else f"{brief.date} AI 快讯"
    meta_line = (
        f'{len(brief.stories)} stories · <a href="{brief.digest_url}">Hex2077 Daily Digest</a>'
        if is_en
        else f'{len(brief.stories)} 条 · <a href="{brief.digest_url}">何夕2077 当期日报</a>'
    )
    page = f"""<!doctype html><html lang="{html_lang}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{page_title}</title><style>
*{{box-sizing:border-box}}body{{font:17px/1.55 system-ui,sans-serif;color:#191b21;max-width:980px;margin:auto;padding:32px 20px}}
h1{{margin:0;font-size:clamp(28px,5vw,44px)}}p,small{{color:#535d69}}video{{display:block;width:100%;background:#f3f4f6;border-radius:12px}}
ol{{list-style:none;padding:0}}li{{display:flex;align-items:baseline;gap:16px;padding:13px 0;border-top:1px solid #dfe3e8}}
small{{display:block;font-size:14px}}a,button{{color:#294baa}}button{{cursor:pointer;border:0;background:#f0f4ff;padding:6px 10px;border-radius:7px;font:600 15px ui-monospace,monospace}}
</style>"""
    page += (
        f"<h1>{heading}</h1><p>{meta_line}</p>"
        '<video controls playsinline preload="metadata" poster="cover.jpg" src="video.mp4"></video>'
        "<ol>" + "".join(rows) + "</ol>"
    )
    page += """<script>
const video=document.querySelector('video');
for(const button of document.querySelectorAll('[data-start]')) button.onclick=()=>{
 video.currentTime=Number(button.dataset.start);video.play().catch(()=>{});video.scrollIntoView({block:'center'});
};
</script></html>"""
    (folder / "watch.html").write_text(page, encoding="utf-8")


@stage("verify")
def verify_film(folder, chapters, duration):
    from open_vivid_dub.media_tools import resolve_ffmpeg

    ffmpeg = resolve_ffmpeg()
    sibling = Path(ffmpeg).with_name("ffprobe")
    ffprobe = str(sibling) if sibling.is_file() else shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("未找到与 FFmpeg 配套的 ffprobe")
    movie = str(folder / "video.mp4")
    probe = json.loads(
        subprocess.check_output(
            [
                ffprobe,
                "-v",
                "error",
                "-show_streams",
                "-show_chapters",
                "-show_format",
                "-of",
                "json",
                movie,
            ]
        )
    )
    video = next(s for s in probe["streams"] if s["codec_type"] == "video")
    audio = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    actual = probe["chapters"]
    if len(actual) != len(chapters) or any(
        a["tags"]["title"] != b["title"]
        or abs(float(a["start_time"]) - b["start"]) > 0.003
        for a, b in zip(actual, chapters)
    ):
        raise ValueError("MP4 章节与实际播报顺序不符")
    if any(abs(float(s["duration"]) - duration) > 0.1 for s in [video, audio]):
        raise ValueError("成片与配音时长不符")
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-xerror",
            "-i",
            movie,
            "-map",
            "0:v:0",
            "-map",
            "0:a:0",
            "-f",
            "null",
            "-",
        ],
        check=True,
    )
    return {
        "duration_seconds": round(float(probe["format"]["duration"]), 3),
        "video": video["codec_name"],
        "dimensions": [video["width"], video["height"]],
        "audio": audio["codec_name"],
        "chapters": len(actual),
        "decoded_to_end": True,
    }


def latest_render_path_for(folder: Path, variant: str) -> Path:
    suffix = "" if variant == "zh" else f".{variant}"
    return folder / ".editor" / "renders" / f"latest{suffix}.json"


def produce(brief, folder, *, prepare_only=False, lang: str = "all"):
    from concurrent.futures import ThreadPoolExecutor

    from pydantic import HttpUrl

    from broadcast import export_broadcast

    variants = edition_variants(lang)
    langs = tuple(dict.fromkeys("en" if v == "en" else "zh" for v in variants))
    scripts = {}
    paths_by_lang = {}
    with ThreadPoolExecutor(max_workers=1) as pool:
        evidence_job = pool.submit(screenshots, brief, folder)
        # Always ensure Chinese script exists when preparing/producing so Studio library detects the edition.
        if "zh" in langs or not (folder / "script.json").is_file():
            scripts["zh"] = write_script(brief, folder, lang="zh")
        if "en" in langs:
            scripts["en"] = write_script(brief, folder, lang="en")
        if not prepare_only:
            settings = load_program(folder.parents[1])
            for target_lang in langs:
                sc = scripts[target_lang]
                lines = [line for s in sc.stories for line in s.narration]
                paths_by_lang[target_lang] = anchor_audio(
                    settings.narration(lines, script=sc, lang=target_lang),
                    folder.parents[1] / ".audio",
                    lang=target_lang,
                    voice=settings.en_voice if target_lang == "en" else None,
                )
        evidence = evidence_job.result()
    for story, record in zip(brief.stories, evidence, strict=True):
        story.evidence_image = record["file"]
        story.evidence_page = HttpUrl(record["url"])
        story.image_credit = record["type"]
        story.evidence_text = record["excerpt"]
        if record["type"] != "日报转述":
            story.related_urls = [brief.digest_url]
            story.supporting_image = f"screens/{story.id}-digest.png"
    save_json(
        folder / "brief.json", brief.model_dump(mode="json", exclude_defaults=True)
    )
    if prepare_only:
        return
    for variant in variants:
        target_lang = "en" if variant == "en" else "zh"
        program = settings.for_variant(variant)
        sc = scripts[target_lang]
        paths = paths_by_lang[target_lang]
        take_ids = [s.id for s in sc.stories for _ in s.narration]
        if program.opening_text(sc, lang=target_lang):
            take_ids.insert(0, "opening")
        if program.closing_text(lang=target_lang):
            take_ids.append("closing")
        if variant == "zh":
            out_dir = folder
            save_json(
                folder / "recording.json",
                {
                    "model": MODEL,
                    "revision": REVISION,
                    "reference": "assets/serena-reference.wav",
                    "reference_sha256": hashlib.sha256(
                        (ROOT / "assets/serena-reference.wav").read_bytes()
                    ).hexdigest(),
                    "voice": "Serena",
                    "seed": 31,
                    "takes": [
                        {"id": item_id, "cache": p.name}
                        for item_id, p in zip(take_ids, paths, strict=True)
                    ],
                },
            )
            duration = export_broadcast(
                brief, sc, paths, out_dir, folder, program=program, lang="zh"
            )
            chapters = json.loads((out_dir / "chapters.json").read_bytes())
            watch_page(brief, out_dir, chapters, evidence, lang="zh")
            quality = verify_film(out_dir, chapters, duration)
            quality["screenshots_by_type"] = dict(Counter(r["type"] for r in evidence))
            save_json(out_dir / "quality.json", quality)
            print(
                f"实跑完成 [ZH] · {len(brief.stories)} 条 · {duration:.1f} 秒\n{out_dir / 'video.mp4'}",
                flush=True,
            )
        else:
            key = program.render_key(sc, lang=target_lang)
            renders = folder / ".editor" / "renders"
            renders.mkdir(parents=True, exist_ok=True)
            out_dir = renders / key
            with tempfile.TemporaryDirectory(dir=renders) as tmp:
                stage_dir = Path(tmp) / "edition"
                stage_dir.mkdir()
                duration = export_broadcast(
                    brief, sc, paths, stage_dir, folder, program=program, lang=target_lang
                )
                chapters = json.loads((stage_dir / "chapters.json").read_bytes())
                quality = verify_film(stage_dir, chapters, duration)
                quality["screenshots_by_type"] = dict(Counter(r["type"] for r in evidence))
                quality["lang"] = target_lang
                save_json(stage_dir / "quality.json", quality)
                save_json(stage_dir / "script.json", sc.model_dump(mode="json"))
                if out_dir.exists():
                    shutil.rmtree(out_dir)
                stage_dir.rename(out_dir)
            save_json(latest_render_path_for(folder, variant), {"version": key})
            print(
                f"实跑完成 [{variant.upper()}] · {len(brief.stories)} 条 · {duration:.1f} 秒\n{out_dir / 'video.mp4'}",
                flush=True,
            )
