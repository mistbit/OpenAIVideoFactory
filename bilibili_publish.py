"""Bilibili publishing via local `biliup` CLI (configuration, payload assembly, execution, receipts)."""

from __future__ import annotations

import base64
import fcntl
import json
import os
import platform
import pty
import re
import select
import shutil
import signal
import subprocess
import tarfile
import tempfile
import threading
import time
import uuid
import zipfile
from contextlib import nullcontext
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, Field, field_validator

from channels import get_channel
from editorial import Brief, save_json
from media_utils import resolve_cache_dir

ROOT = Path(__file__).resolve().parent
DEFAULT_BINARY = ROOT / ".tools" / "bin" / "biliup"
DEFAULT_COOKIES = ROOT / ".cache" / "bilibili" / "cookies.json"
SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
_INSTALL_LOCK = threading.Lock()


def is_biliup_installing() -> bool:
    return _INSTALL_LOCK.locked()

# Bilibili requires at least 4 hours lead time and at most 15 days for scheduled publish.
MIN_SCHEDULE_LEAD_SECONDS = 4 * 3600 + 60
MAX_SCHEDULE_LEAD_SECONDS = 15 * 24 * 3600

DEFAULT_CHANNEL_TID: dict[str, int] = {
    "ai": 231,
    "hardtech": 95,
    "dev": 231,
    "auto": 227,
    "leaderboards": 231,
}

BILIBILI_PARTITIONS: tuple[dict[str, Any], ...] = (
    {"tid": 231, "group": "科技", "label": "科技 · 计算机技术"},
    {"tid": 230, "group": "科技", "label": "科技 · 软件应用"},
    {"tid": 95, "group": "科技", "label": "科技 · 数码"},
    {"tid": 232, "group": "科技", "label": "科技 · 科工机械"},
    {"tid": 233, "group": "科技", "label": "科技 · 极客DIY"},
    {"tid": 201, "group": "知识", "label": "知识 · 科学科普"},
    {"tid": 207, "group": "知识", "label": "知识 · 财经商业"},
    {"tid": 208, "group": "知识", "label": "知识 · 校园学习"},
    {"tid": 209, "group": "知识", "label": "知识 · 职业职场"},
    {"tid": 227, "group": "汽车", "label": "汽车 · 智能出行"},
    {"tid": 240, "group": "汽车", "label": "汽车 · 汽车极客"},
    {"tid": 224, "group": "汽车", "label": "汽车 · 汽车生活"},
    {"tid": 202, "group": "资讯", "label": "资讯 · 热点"},
    {"tid": 203, "group": "资讯", "label": "资讯 · 环球"},
    {"tid": 205, "group": "资讯", "label": "资讯 · 综合"},
)

BILIUP_SUBMIT_MODES = ("web", "app", "b-cut-android")
BILIUP_LINES = (
    "auto",
    "bda2",
    "bldsa",
    "tx",
    "txa",
    "alia",
    "akbd",
    "estx",
    "cnbldsa",
    "andsa",
    "atdsa",
    "cnbd",
    "anbd",
    "atbd",
    "cntx",
    "antx",
    "attx",
)

_DEFAULT_SUPPORTED_FLAGS: frozenset[str] = frozenset(
    {
        "--submit",
        "--config",
        "--line",
        "--limit",
        "--copyright",
        "--source",
        "--tid",
        "--tid-v2",
        "--cover",
        "--title",
        "--desc",
        "--dynamic",
        "--tag",
        "--dtime",
        "--no-reprint",
        "--is-only-self",
        "--extra-fields",
    }
)

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_BVID_RE = re.compile(r"\b(BV[0-9A-Za-z]{10})\b")
_AID_JSON_RE = re.compile(r'"aid"\s*:\s*(\d+)')
_AID_TEXT_RE = re.compile(r"(?:\bav|\baid[=:\s]+)(\d+)\b", re.IGNORECASE)
_RELATIVE_SCHEDULE_RE = re.compile(r"^\+(\d+)([mhd])$", re.IGNORECASE)
_FLAG_RE = re.compile(r"(?<![A-Za-z0-9-])(--[a-z0-9][a-z0-9-]*)")


class BilibiliPublishError(RuntimeError):
    """User-facing error raised during Bilibili publish preparation or upload."""


def _validate_extra_fields_json(value: str | None) -> str:
    text = (value or "").strip()
    if not text:
        return ""
    try:
        parsed = json.loads(text)
    except ValueError as exc:
        raise ValueError("扩展参数 extra_fields 必须是合法的 JSON 对象") from exc
    if not isinstance(parsed, dict):
        raise ValueError("扩展参数 extra_fields 必须是 JSON 对象（例如 {\"is_ai\": 1}）")
    return json.dumps(parsed, ensure_ascii=False, separators=(",", ":"))


class BilibiliPublishConfig(BaseModel):
    tid: int = Field(default=231, ge=1)
    tid_v2: int | None = Field(default=None, ge=1)
    copyright: Literal[1, 2] = 1
    source: str = Field(default="", max_length=200)
    submit: Literal["web", "app", "b-cut-android"] = "web"
    line: Literal[
        "auto",
        "bda2",
        "bldsa",
        "tx",
        "txa",
        "alia",
        "akbd",
        "estx",
        "cnbldsa",
        "andsa",
        "atdsa",
        "cnbd",
        "anbd",
        "atbd",
        "cntx",
        "antx",
        "attx",
    ] = "auto"
    limit: int = Field(default=3, ge=1, le=8)
    publish_mode: Literal["only_self", "scheduled", "public"] = "only_self"
    no_reprint: bool = True
    include_chapters: bool = True
    desc_mode: Literal["long", "short"] = "long"
    dynamic_template: str = Field(default="", max_length=233)
    section_id: int | None = Field(default=None, ge=1)
    extra_fields: str = Field(default="", max_length=1000)

    @field_validator("source", "dynamic_template", mode="before")
    @classmethod
    def _strip_text(cls, value: Any) -> str:
        return str(value or "").strip()

    @field_validator("extra_fields", mode="before")
    @classmethod
    def _check_extra_fields(cls, value: Any) -> str:
        return _validate_extra_fields_json(None if value is None else str(value))


class BilibiliUploadRequest(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    desc: str | None = Field(default=None, max_length=2400)
    desc_mode: Literal["long", "short"] | None = None
    tags: list[str] | str | None = None
    tid: int | None = Field(default=None, ge=1)
    tid_v2: int | None = Field(default=None, ge=1)
    copyright: Literal[1, 2] | None = None
    source: str | None = Field(default=None, max_length=200)
    publish_mode: Literal["only_self", "scheduled", "public"] | None = None
    dtime: int | str | None = None
    dynamic: str | None = Field(default=None, max_length=233)
    include_chapters: bool | None = None
    no_reprint: bool | None = None
    submit: Literal["web", "app", "b-cut-android"] | None = None
    line: (
        Literal[
            "auto",
            "bda2",
            "bldsa",
            "tx",
            "txa",
            "alia",
            "akbd",
            "estx",
            "cnbldsa",
            "andsa",
            "atdsa",
            "cnbd",
            "anbd",
            "atbd",
            "cntx",
            "antx",
            "attx",
        ]
        | None
    ) = None
    limit: int | None = Field(default=None, ge=1, le=8)
    section_id: int | None = Field(default=None, ge=1)
    extra_fields: str | None = Field(default=None, max_length=1000)
    force: bool = False
    dry_run: bool = False

    @field_validator("extra_fields", mode="before")
    @classmethod
    def _check_req_extra_fields(cls, value: Any) -> str | None:
        if value is None:
            return None
        return _validate_extra_fields_json(str(value))


def strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text or "")


def _spaced_title(text: str) -> str:
    s = re.sub(r"([\u3400-\u9fff])([a-zA-Z0-9])", r"\1 \2", text)
    return re.sub(r"([a-zA-Z0-9])([\u3400-\u9fff])", r"\1 \2", s)


def resolve_biliup_bin() -> Path | None:
    env_bin = os.getenv("BILIUP_BIN", "").strip()
    if env_bin:
        cand = Path(env_bin).expanduser()
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand.resolve()
    if DEFAULT_BINARY.is_file() and os.access(DEFAULT_BINARY, os.X_OK):
        return DEFAULT_BINARY.resolve()
    found = shutil.which("biliup")
    return Path(found).resolve() if found else None


def resolve_cookies_path(override: Path | str | None = None) -> Path:
    if override is not None and str(override).strip():
        return Path(override).expanduser().resolve()
    env_cookies = os.getenv("BILIUP_COOKIES", "").strip()
    if env_cookies:
        return Path(env_cookies).expanduser().resolve()
    return (resolve_cache_dir(ROOT) / "bilibili" / "cookies.json").resolve()


def default_bilibili_config(channel: str = "ai") -> BilibiliPublishConfig:
    return BilibiliPublishConfig(tid=DEFAULT_CHANNEL_TID.get(channel, 231))


def load_bilibili_config(ch_root: Path, *, channel: str = "ai") -> BilibiliPublishConfig:
    path = Path(ch_root) / ".bilibili-settings.json"
    if not path.is_file():
        return default_bilibili_config(channel)
    try:
        raw = json.loads(path.read_bytes())
        if isinstance(raw, dict):
            return BilibiliPublishConfig.model_validate(
                {"tid": DEFAULT_CHANNEL_TID.get(channel, 231), **raw}
            )
    except Exception:
        pass
    return default_bilibili_config(channel)


def save_bilibili_config(ch_root: Path, config: BilibiliPublishConfig) -> BilibiliPublishConfig:
    validated = BilibiliPublishConfig.model_validate(config.model_dump())
    save_json(Path(ch_root) / ".bilibili-settings.json", validated.model_dump())
    return validated


def biliup_version(binary: Path | None = None) -> str:
    bin_path = binary or resolve_biliup_bin()
    if not bin_path or not bin_path.is_file():
        return ""
    try:
        proc = subprocess.run(
            [str(bin_path), "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    if proc.returncode != 0:
        return ""
    text = strip_ansi(proc.stdout or proc.stderr).strip()
    return text.splitlines()[0].strip() if text else ""


def _mask_mid(mid: Any) -> str:
    raw = str(mid or "").strip()
    if not raw:
        return ""
    if len(raw) >= 5:
        return f"{raw[:2]}***{raw[-2:]}"
    if len(raw) >= 2:
        return f"{raw[0]}***"
    return "***"


def inspect_cookies(cookies_path: Path | None = None) -> dict[str, Any]:
    path = resolve_cookies_path(cookies_path)
    empty = {
        "exists": False,
        "valid_json": False,
        "has_session": False,
        "expired": False,
        "mid_masked": "",
        "expires_at": None,
    }
    if not path.is_file():
        return empty
    try:
        raw = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return {**empty, "exists": True}
    if not isinstance(raw, dict):
        return {**empty, "exists": True}

    cookie_items = []
    cookie_info = raw.get("cookie_info")
    if isinstance(cookie_info, dict) and isinstance(cookie_info.get("cookies"), list):
        cookie_items = [c for c in cookie_info["cookies"] if isinstance(c, dict)]
    elif isinstance(raw.get("cookies"), list):
        cookie_items = [c for c in raw["cookies"] if isinstance(c, dict)]

    cookie_map = {
        str(item.get("name")): item
        for item in cookie_items
        if item.get("name")
    }
    token_info = raw.get("token_info") if isinstance(raw.get("token_info"), dict) else {}

    sess_val = str(cookie_map.get("SESSDATA", {}).get("value") or raw.get("SESSDATA") or "").strip()
    access_val = str(token_info.get("access_token") or raw.get("access_token") or "").strip()
    has_session = bool(sess_val or access_val)

    mid_raw = (
        token_info.get("mid")
        or cookie_map.get("DedeUserID", {}).get("value")
        or raw.get("DedeUserID")
        or ""
    )
    expires_ts = (
        cookie_map.get("SESSDATA", {}).get("expires")
        or cookie_map.get("DedeUserID", {}).get("expires")
    )
    expires_at = None
    expired = False
    if isinstance(expires_ts, (int, float)) and expires_ts > 0:
        try:
            expires_at = datetime.fromtimestamp(float(expires_ts), tz=SHANGHAI_TZ).isoformat(
                timespec="seconds"
            )
            expired = float(expires_ts) <= time.time()
            if expired:
                has_session = False
        except (OverflowError, OSError, ValueError):
            expires_at = None

    return {
        "exists": True,
        "valid_json": True,
        "has_session": has_session,
        "expired": expired,
        "mid_masked": _mask_mid(mid_raw),
        "expires_at": expires_at,
    }


def bilibili_status(
    ch_root: Path,
    *,
    channel: str = "ai",
    cookies_path: Path | None = None,
) -> dict[str, Any]:
    binary = resolve_biliup_bin()
    version = biliup_version(binary) if binary else ""
    cookie_path = resolve_cookies_path(cookies_path)
    cookies = inspect_cookies(cookie_path)
    config = load_bilibili_config(ch_root, channel=channel)
    ready = bool(binary and version and cookies["has_session"])
    return {
        "ready": ready,
        "binary": {
            "installed": bool(binary),
            "runnable": bool(binary and version),
            "path": str(binary) if binary else "",
            "version": version,
        },
        "cookies": {
            **cookies,
            "path": str(cookie_path),
        },
        "config": config.model_dump(),
        "partitions": list(BILIBILI_PARTITIONS),
        "lines": list(BILIUP_LINES),
        "submits": list(BILIUP_SUBMIT_MODES),
        "hints": {
            "install": "./studio bilibili install",
            "login": "./studio bilibili login",
            "renew": "./studio bilibili renew",
            "seasons": "./studio bilibili seasons",
        },
    }


def _platform_asset_candidates() -> tuple[str, ...]:
    sys_name = platform.system().lower()
    arch = platform.machine().lower()
    if sys_name == "darwin":
        if arch in ("arm64", "aarch64"):
            return ("aarch64-macos",)
        return ("x86_64-macos",)
    if sys_name == "linux":
        if arch in ("arm64", "aarch64"):
            return ("aarch64-linux",)
        return ("x86_64-linux", "x86_64-linux-musl")
    raise BilibiliPublishError(f"暂不支持自动安装到当前系统架构：{sys_name}/{arch}")


def _pick_asset_url(assets: list[tuple[str, str]], targets: tuple[str, ...]) -> tuple[str, str] | None:
    for target in targets:
        for name, url in assets:
            lower = name.lower()
            if "biliupr" in lower and target in lower and (
                lower.endswith(".tar.xz") or lower.endswith(".tar.gz") or lower.endswith(".zip")
            ):
                return name, url
    return None


def _release_assets_via_api(client: httpx.Client, repo: str, version: str | None) -> tuple[str, list[tuple[str, str]]] | None:
    url = (
        f"https://api.github.com/repos/{repo}/releases/tags/{version}"
        if version
        else f"https://api.github.com/repos/{repo}/releases/latest"
    )
    res = client.get(url, headers={"Accept": "application/vnd.github+json"})
    if res.status_code in (403, 404, 429):
        return None
    res.raise_for_status()
    data = res.json()
    tag = str(data.get("tag_name") or version or "")
    assets = [
        (str(a.get("name") or ""), str(a.get("browser_download_url") or ""))
        for a in (data.get("assets") or [])
        if isinstance(a, dict) and a.get("name") and a.get("browser_download_url")
    ]
    return tag, assets


def _release_assets_via_web(client: httpx.Client, repo: str, version: str | None) -> tuple[str, list[tuple[str, str]]] | None:
    tags: list[str]
    if version:
        tags = [version]
    else:
        atom = client.get(f"https://github.com/{repo}/releases.atom")
        atom.raise_for_status()
        tags = re.findall(r"<id>tag:github\.com,2008:Repository/\d+/([^<]+)</id>", atom.text)
    for tag in tags[:5]:
        exp = client.get(f"https://github.com/{repo}/releases/expanded_assets/{tag}")
        if exp.status_code == 404:
            continue
        exp.raise_for_status()
        paths = re.findall(r'href="(/[^"]+/releases/download/[^"]+)"', exp.text)
        assets = [(Path(p).name, f"https://github.com{p}") for p in paths]
        if assets:
            return tag, assets
    return None


def _safe_extract_archive(archive: Path, dest_dir: Path) -> None:
    dest_root = dest_dir.resolve()
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as zf:
            for member in zf.infolist():
                target = (dest_root / member.filename).resolve()
                if not target.is_relative_to(dest_root):
                    raise BilibiliPublishError("下载压缩包包含非法路径")
            zf.extractall(dest_root)
        return
    with tarfile.open(archive, "r:*") as tf:
        for member in tf.getmembers():
            target = (dest_root / member.name).resolve()
            if not target.is_relative_to(dest_root):
                raise BilibiliPublishError("下载压缩包包含非法路径")
        tf.extractall(dest_root, filter="data")


def install_biliup(dest: Path | None = None, *, version: str | None = None) -> Path:
    if not _INSTALL_LOCK.acquire(blocking=False):
        raise BilibiliPublishError("biliup 正在安装中，请稍候完成后再试")
    try:
        target_path = Path(dest or DEFAULT_BINARY).expanduser().resolve()
        target_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_root = resolve_cache_dir(ROOT) / "tmp"
        tmp_root.mkdir(parents=True, exist_ok=True)
        arch_candidates = _platform_asset_candidates()
        repos = ("biliup/biliup", "biliup/biliup-rs")

        chosen: tuple[str, str, str] | None = None
        with httpx.Client(follow_redirects=True, timeout=30.0) as client:
            for repo in repos:
                info = None
                try:
                    info = _release_assets_via_api(client, repo, version)
                except httpx.HTTPError:
                    info = None
                if info is None:
                    try:
                        info = _release_assets_via_web(client, repo, version)
                    except httpx.HTTPError:
                        info = None
                if not info:
                    continue
                tag, assets = info
                picked = _pick_asset_url(assets, arch_candidates)
                if picked:
                    chosen = (tag, picked[0], picked[1])
                    break
            if not chosen:
                raise BilibiliPublishError(
                    "未能在 GitHub Releases 找到匹配当前平台的 biliup 二进制包，请检查网络或代理设置。"
                )
            _, asset_name, asset_url = chosen
            with tempfile.TemporaryDirectory(dir=tmp_root) as td:
                td_path = Path(td)
                archive_path = td_path / asset_name
                with client.stream("GET", asset_url, timeout=120.0) as resp:
                    resp.raise_for_status()
                    with archive_path.open("wb") as fh:
                        for chunk in resp.iter_bytes():
                            fh.write(chunk)
                extract_dir = td_path / "extract"
                extract_dir.mkdir()
                _safe_extract_archive(archive_path, extract_dir)
                binaries = [
                    p
                    for p in extract_dir.rglob("*")
                    if p.is_file() and p.name in ("biliup", "biliup.exe")
                ]
                if not binaries:
                    raise BilibiliPublishError("解压 biliup 安装包后未找到可执行文件")
                staged = target_path.with_name(
                    f".{target_path.name}.{uuid.uuid4().hex[:8]}.tmp"
                )
                try:
                    shutil.copy2(binaries[0], staged)
                    staged.chmod(0o755)
                    if platform.system().lower() == "darwin":
                        subprocess.run(
                            ["xattr", "-d", "com.apple.quarantine", str(staged)],
                            check=False,
                            capture_output=True,
                        )
                    if not biliup_version(staged):
                        raise BilibiliPublishError(
                            "biliup 安装包校验失败，无法在当前系统执行，请检查架构或权限。"
                        )
                    staged.replace(target_path)
                except Exception:
                    staged.unlink(missing_ok=True)
                    raise
        return target_path
    finally:
        _INSTALL_LOCK.release()


def _secure_cookies_file(path: Path) -> None:
    if path.parent.is_dir():
        try:
            path.parent.chmod(0o700)
        except OSError:
            pass
    if path.is_file():
        try:
            path.chmod(0o600)
        except OSError:
            pass


def run_biliup_login(cookies_path: Path | None = None, binary: Path | None = None) -> int:
    bin_path = binary or resolve_biliup_bin()
    if not bin_path:
        raise BilibiliPublishError("未安装 biliup，请先运行 ./studio bilibili install")
    cpath = resolve_cookies_path(cookies_path)
    cpath.parent.mkdir(parents=True, exist_ok=True)
    try:
        cpath.parent.chmod(0o700)
    except OSError:
        pass
    try:
        proc = subprocess.run(
            [str(bin_path), "-u", str(cpath), "login"],
            cwd=str(cpath.parent),
            check=False,
        )
    finally:
        (cpath.parent / "qrcode.png").unlink(missing_ok=True)
    _secure_cookies_file(cpath)
    return proc.returncode


def logout_biliup(cookies_path: Path | None = None) -> bool:
    cpath = resolve_cookies_path(cookies_path)
    if cpath.is_file():
        cpath.unlink()
        return True
    return False


def _int_or_none(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        iv = int(value)
        return iv if iv > 0 else None
    except (TypeError, ValueError):
        return None


def list_biliup_seasons_structured(
    cookies_path: Path | None = None, binary: Path | None = None
) -> dict[str, Any]:
    from pipeline_tasks import sanitize_text

    bin_path = binary or resolve_biliup_bin()
    if not bin_path:
        raise BilibiliPublishError("未安装 biliup，请先运行 ./studio bilibili install")
    cpath = resolve_cookies_path(cookies_path)
    if not cpath.is_file():
        raise BilibiliPublishError("尚未登录 B 站，请先运行 ./studio bilibili login")
    proc = subprocess.run(
        [str(bin_path), "-u", str(cpath), "season", "list", "--json"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    out = sanitize_text(
        strip_ansi("\n".join(part for part in (proc.stdout, proc.stderr) if part)).strip(),
        max_len=8000,
    )
    if proc.returncode != 0:
        raise BilibiliPublishError(out or "获取 B 站合集列表失败，请检查登录状态。")

    items: list[dict[str, Any]] = []
    raw_stdout = strip_ansi(proc.stdout or "").strip()
    parsed: Any = None
    if raw_stdout:
        try:
            parsed = json.loads(raw_stdout)
        except ValueError:
            parsed = None

    seasons_list: list[Any] = []
    if isinstance(parsed, list):
        seasons_list = parsed
    elif isinstance(parsed, dict):
        for key in ("seasons", "data", "list", "items"):
            cand = parsed.get(key)
            if isinstance(cand, list):
                seasons_list = cand
                break
            if isinstance(cand, dict):
                for sub_key in ("seasons", "list", "items"):
                    if isinstance(cand.get(sub_key), list):
                        seasons_list = cand[sub_key]
                        break
                if seasons_list:
                    break

    for entry in seasons_list:
        if not isinstance(entry, dict):
            continue
        season_obj = entry.get("season") if isinstance(entry.get("season"), dict) else entry
        season_id = _int_or_none(season_obj.get("id") or entry.get("season_id") or entry.get("id"))
        season_name = str(
            season_obj.get("title")
            or season_obj.get("name")
            or entry.get("title")
            or entry.get("name")
            or (f"合集 {season_id}" if season_id else "未命名合集")
        ).strip()
        raw_sections = entry.get("sections") or season_obj.get("sections") or []
        if isinstance(raw_sections, dict):
            raw_sections = raw_sections.get("sections") or []
        if not isinstance(raw_sections, list):
            continue
        for sec in raw_sections:
            if not isinstance(sec, dict):
                continue
            sec_id = _int_or_none(sec.get("id") or sec.get("section_id"))
            if sec_id is None:
                continue
            sec_name = str(sec.get("title") or sec.get("name") or f"小节 {sec_id}").strip()
            items.append(
                {
                    "season_id": season_id,
                    "season_name": season_name,
                    "section_id": sec_id,
                    "section_name": sec_name,
                    "label": f"{season_name} / {sec_name} ({sec_id})",
                }
            )

    return {"items": items, "raw": out}


class BilibiliQRLoginManager:
    """Manage a single background `biliup login` QR session via PTY without terminal interaction."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._start_lock = threading.Lock()
        self._session_id = ""
        self._state = "idle"
        self._qr_data_url = ""
        self._message = ""
        self._started_at = ""
        self._proc: subprocess.Popen[bytes] | None = None
        self._master_fd: int | None = None
        self._session_dir: Path | None = None
        self._stop_event: threading.Event | None = None

    def _snapshot(self) -> dict[str, str]:
        return {
            "session_id": self._session_id,
            "state": self._state,
            "qr_data_url": self._qr_data_url,
            "message": self._message,
            "started_at": self._started_at,
        }

    def status(self) -> dict[str, str]:
        with self._lock:
            return self._snapshot()

    @staticmethod
    def _terminate_proc(proc: subprocess.Popen[bytes] | None) -> None:
        if proc is None or proc.poll() is not None:
            return
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                proc.send_signal(sig)
                proc.wait(timeout=0.6)
                return
            except (OSError, subprocess.TimeoutExpired):
                continue
        try:
            proc.kill()
            proc.wait(timeout=0.6)
        except (OSError, subprocess.TimeoutExpired):
            pass

    @staticmethod
    def _drain_pty(master_fd: int, max_wait: float = 0.0) -> bytes:
        chunks: list[bytes] = []
        deadline = time.monotonic() + max_wait
        while True:
            wait = max(0.0, min(0.15, deadline - time.monotonic())) if max_wait > 0 else 0.0
            try:
                ready, _, _ = select.select([master_fd], [], [], wait)
            except (OSError, ValueError):
                break
            if not ready:
                if time.monotonic() >= deadline:
                    break
                continue
            try:
                data = os.read(master_fd, 4096)
            except OSError:
                break
            if not data:
                break
            chunks.append(data)
            deadline = min(deadline, time.monotonic() + 0.08)
        return b"".join(chunks)

    @staticmethod
    def _qr_menu_steps(menu_text: str) -> int:
        lines = [strip_ansi(line) for line in menu_text.splitlines() if line.strip()]
        cur_idx = next((idx for idx, line in enumerate(lines) if "❯" in line), None)
        qr_idx = next((idx for idx, line in enumerate(lines) if "扫码登录" in line), None)
        if cur_idx is not None and qr_idx is not None:
            return max(0, qr_idx - cur_idx)
        return 1

    def cancel(self) -> dict[str, str]:
        fd_to_close: int | None = None
        dir_to_clean: Path | None = None
        with self._lock:
            proc = self._proc
            stop_event = self._stop_event
            if self._master_fd is not None:
                fd_to_close = self._master_fd
                self._master_fd = None
            if self._session_dir is not None:
                dir_to_clean = self._session_dir
                self._session_dir = None
            had_live = self._state == "waiting" or (proc is not None and proc.poll() is None)
            if stop_event is not None:
                stop_event.set()
            self._proc = None
            self._stop_event = None
            if had_live:
                self._state = "cancelled"
                self._qr_data_url = ""
                self._message = "已取消扫码登录"
            snap = self._snapshot()

        self._terminate_proc(proc)
        if fd_to_close is not None:
            try:
                os.close(fd_to_close)
            except OSError:
                pass
        if dir_to_clean is not None:
            shutil.rmtree(dir_to_clean, ignore_errors=True)
        return snap

    def _watch(
        self,
        session_id: str,
        proc: subprocess.Popen[bytes],
        master_fd: int,
        session_dir: Path,
        cookies_path: Path,
        timeout_seconds: float,
        stop_event: threading.Event,
    ) -> None:
        from pipeline_tasks import sanitize_text

        buf = bytearray()
        deadline = time.monotonic() + max(10.0, float(timeout_seconds))
        expired = False
        try:
            while proc.poll() is None and not stop_event.is_set():
                try:
                    ready, _, _ = select.select([master_fd], [], [], 0.25)
                except (OSError, ValueError):
                    break
                if ready:
                    try:
                        chunk = os.read(master_fd, 4096)
                        if chunk:
                            buf.extend(chunk)
                            if len(buf) > 16384:
                                del buf[:-8192]
                    except OSError:
                        break
                if time.monotonic() >= deadline:
                    expired = True
                    self._terminate_proc(proc)
                    break

            if not stop_event.is_set():
                buf.extend(self._drain_pty(master_fd, max_wait=0.2))
                rc = proc.wait() if proc.poll() is None else proc.returncode
                _secure_cookies_file(cookies_path)
                cookie_ok = inspect_cookies(cookies_path).get("has_session", False)
                out_text = sanitize_text(
                    strip_ansi(bytes(buf).decode("utf-8", "replace")).strip(),
                    max_len=240,
                )
                with self._lock:
                    if self._session_id == session_id and self._state == "waiting":
                        self._qr_data_url = ""
                        self._proc = None
                        if expired:
                            self._state = "expired"
                            self._message = "二维码已过期，请点击重新生成后再扫码"
                        elif rc == 0 and cookie_ok:
                            self._state = "done"
                            self._message = "B 站扫码登录成功"
                        else:
                            self._state = "error"
                            self._message = out_text or "扫码登录未完成，请重试"
        finally:
            fd_to_close: int | None = None
            dir_to_clean: Path | None = None
            with self._lock:
                if self._master_fd == master_fd:
                    self._master_fd = None
                    fd_to_close = master_fd
                if self._session_dir == session_dir:
                    self._session_dir = None
                    dir_to_clean = session_dir
                if self._session_id == session_id and self._proc is proc:
                    self._proc = None
            if fd_to_close is not None:
                try:
                    os.close(fd_to_close)
                except OSError:
                    pass
            if dir_to_clean is not None:
                shutil.rmtree(dir_to_clean, ignore_errors=True)

    def start(
        self,
        cookies_path: Path | None = None,
        binary: Path | None = None,
        timeout_seconds: float = 180.0,
    ) -> dict[str, str]:
        with self._start_lock:
            bin_path = binary or resolve_biliup_bin()
            if not bin_path:
                raise BilibiliPublishError("未安装 biliup，请先点击一键安装 biliup")
            cpath = resolve_cookies_path(cookies_path)
            cpath.parent.mkdir(parents=True, exist_ok=True)
            try:
                cpath.parent.chmod(0o700)
            except OSError:
                pass

            self.cancel()

            session_id = uuid.uuid4().hex[:12]
            session_dir = resolve_cache_dir(ROOT) / "bilibili" / f"qr-{session_id}"
            session_dir.mkdir(parents=True, exist_ok=True)
            try:
                session_dir.chmod(0o700)
            except OSError:
                pass

            master_fd, slave_fd = pty.openpty()
            proc: subprocess.Popen[bytes] | None = None
            try:
                proc = subprocess.Popen(
                    [str(bin_path), "-u", str(cpath), "login"],
                    cwd=str(session_dir),
                    stdin=slave_fd,
                    stdout=slave_fd,
                    stderr=slave_fd,
                    close_fds=True,
                    start_new_session=True,
                )
            except Exception:
                os.close(slave_fd)
                os.close(master_fd)
                shutil.rmtree(session_dir, ignore_errors=True)
                raise
            os.close(slave_fd)

            try:
                menu_chunks = bytearray()
                menu_deadline = time.monotonic() + 4.0
                saw_prompt_at: float | None = None
                while time.monotonic() < menu_deadline and proc.poll() is None:
                    chunk = self._drain_pty(master_fd, max_wait=0.35)
                    if chunk:
                        menu_chunks.extend(chunk)
                        text = menu_chunks.decode("utf-8", "replace")
                        if "扫码登录" in text:
                            break
                        if "?" in text and saw_prompt_at is None:
                            saw_prompt_at = time.monotonic()
                    if saw_prompt_at is not None and time.monotonic() - saw_prompt_at >= 0.4:
                        break
                menu_text = menu_chunks.decode("utf-8", "replace")
                if proc.poll() is not None:
                    raise BilibiliPublishError("biliup 登录进程提前退出，请稍后重试")

                steps = self._qr_menu_steps(menu_text)
                os.write(master_fd, (b"\x1b[B" * steps) + b"\r")

                qr_file = session_dir / "qrcode.png"
                qr_bytes = b""
                prev_size = -1
                qr_deadline = time.monotonic() + 8.0
                while time.monotonic() < qr_deadline and proc.poll() is None:
                    self._drain_pty(master_fd, max_wait=0.1)
                    if qr_file.is_file():
                        candidate = qr_file.read_bytes()
                        if candidate.startswith(b"\x89PNG\r\n\x1a\n"):
                            if b"IEND\xaeB`\x82" in candidate:
                                qr_bytes = candidate
                                break
                            if len(candidate) > 100 and len(candidate) == prev_size:
                                qr_bytes = candidate
                                break
                        prev_size = len(candidate)
                    time.sleep(0.1)

                if not qr_bytes:
                    raise BilibiliPublishError("未能生成 B 站登录二维码，请检查网络后重试")
            except Exception as exc:
                self._terminate_proc(proc)
                try:
                    os.close(master_fd)
                except OSError:
                    pass
                shutil.rmtree(session_dir, ignore_errors=True)
                if isinstance(exc, BilibiliPublishError):
                    raise
                raise BilibiliPublishError(f"启动扫码登录失败：{exc}") from exc

            qr_data_url = "data:image/png;base64," + base64.b64encode(qr_bytes).decode("ascii")
            stop_event = threading.Event()
            with self._lock:
                self._session_id = session_id
                self._state = "waiting"
                self._qr_data_url = qr_data_url
                self._message = "请使用手机 B 站 App 扫描二维码并确认"
                self._started_at = datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds")
                self._proc = proc
                self._master_fd = master_fd
                self._session_dir = session_dir
                self._stop_event = stop_event
                snap = self._snapshot()

            threading.Thread(
                target=self._watch,
                args=(session_id, proc, master_fd, session_dir, cpath, timeout_seconds, stop_event),
                daemon=True,
            ).start()
            return snap


QR_LOGIN_MANAGER = BilibiliQRLoginManager()


def renew_biliup_login(cookies_path: Path | None = None, binary: Path | None = None) -> dict[str, Any]:
    from pipeline_tasks import sanitize_text

    bin_path = binary or resolve_biliup_bin()
    if not bin_path:
        raise BilibiliPublishError("未安装 biliup，请先运行 ./studio bilibili install")
    cpath = resolve_cookies_path(cookies_path)
    if not cpath.is_file():
        raise BilibiliPublishError("尚未找到 B 站登录凭据，请先运行 ./studio bilibili login 扫码登录")
    proc = subprocess.run(
        [str(bin_path), "-u", str(cpath), "renew"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    _secure_cookies_file(cpath)
    raw = strip_ansi("\n".join(part for part in (proc.stdout, proc.stderr) if part)).strip()
    clean = sanitize_text(raw, max_len=400)
    ok = proc.returncode == 0
    return {
        "ok": ok,
        "message": clean or ("登录态验证并刷新成功" if ok else "登录态刷新失败，请重新扫码登录"),
    }


def list_biliup_seasons(cookies_path: Path | None = None, binary: Path | None = None) -> str:
    from pipeline_tasks import sanitize_text

    bin_path = binary or resolve_biliup_bin()
    if not bin_path:
        raise BilibiliPublishError("未安装 biliup，请先运行 ./studio bilibili install")
    cpath = resolve_cookies_path(cookies_path)
    if not cpath.is_file():
        raise BilibiliPublishError("尚未登录 B 站，请先运行 ./studio bilibili login")
    proc = subprocess.run(
        [str(bin_path), "-u", str(cpath), "season", "list"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    out = sanitize_text(
        strip_ansi("\n".join(part for part in (proc.stdout, proc.stderr) if part)).strip(),
        max_len=4000,
    )
    if proc.returncode != 0:
        raise BilibiliPublishError(out or "获取 B 站合集列表失败，请检查登录状态。")
    return out


def parse_schedule_time(value: str | int, *, now: float | None = None) -> int:
    base_now = time.time() if now is None else float(now)
    if isinstance(value, bool):
        raise BilibiliPublishError("定时发布时间格式无效")
    if isinstance(value, int):
        ts = value
    else:
        text = str(value or "").strip()
        if not text:
            raise BilibiliPublishError("请指定定时发布时间")
        if text.isdigit():
            ts = int(text)
        elif match := _RELATIVE_SCHEDULE_RE.match(text):
            amount = int(match.group(1))
            unit = match.group(2).lower()
            mult = {"m": 60, "h": 3600, "d": 86400}[unit]
            ts = int(round(base_now + amount * mult))
        else:
            normalized = text[:-1] + "+00:00" if text.endswith("Z") else text
            try:
                dt = datetime.fromisoformat(normalized)
            except ValueError as exc:
                raise BilibiliPublishError(
                    f"无法解析定时时间「{text}」，支持 +5h / 2026-12-08 20:00 / 10位时间戳"
                ) from exc
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=SHANGHAI_TZ)
            ts = int(dt.timestamp())

    if ts < int(base_now + MIN_SCHEDULE_LEAD_SECONDS):
        raise BilibiliPublishError("定时发布时间必须晚于当前时间至少 4 小时")
    if ts > int(base_now + MAX_SCHEDULE_LEAD_SECONDS):
        raise BilibiliPublishError("定时发布时间不能超过当前时间 15 天")
    return ts


def normalize_tags(tags: list[str] | str | None, fallback: tuple[str, ...] = ()) -> list[str]:
    if tags is None:
        raw_items: list[str] = []
    elif isinstance(tags, str):
        raw_items = re.split(r"[,，\n]+", tags)
    else:
        raw_items = [str(t) for t in tags]

    cleaned: list[str] = []
    seen: set[str] = set()
    for candidate in raw_items:
        item = candidate.strip().lstrip("#").strip()
        if not item:
            continue
        if len(item) > 20:
            item = item[:20].strip()
        if item and item.lower() not in seen:
            seen.add(item.lower())
            cleaned.append(item)
        if len(cleaned) >= 10:
            break

    if not cleaned and fallback:
        return normalize_tags(list(fallback), fallback=())
    return cleaned


def format_chapters_block(chapters: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for item in chapters:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        start = max(0, int(float(item.get("start") or 0)))
        mins, secs = divmod(start, 60)
        lines.append(f"{mins:02d}:{secs:02d} {_spaced_title(title)}")
    if not lines:
        return ""
    return "【章节时间轴】\n" + "\n".join(lines)


def _is_valid_bilibili_render_dir(place: Path) -> bool:
    if not all((place / f).is_file() for f in ("video.mp4", "chapters.json", "quality.json")):
        return False
    try:
        quality = json.loads((place / "quality.json").read_bytes())
    except (OSError, ValueError):
        return False
    return (
        isinstance(quality, dict)
        and quality.get("dimensions") == [1920, 1080]
        and quality.get("target", "bilibili") == "bilibili"
    )


def resolve_bilibili_render(folder: Path) -> tuple[str, Path]:
    folder = Path(folder).resolve()
    latest = folder / ".editor" / "renders" / "latest.json"
    candidates: list[str] = []
    if latest.is_file():
        try:
            ver = str(json.loads(latest.read_bytes()).get("version") or "").strip()
            if ver:
                candidates.append(ver)
        except (OSError, ValueError):
            pass
    candidates.append("original")

    for version in dict.fromkeys(candidates):
        if version == "original":
            place = folder
        elif re.fullmatch(r"[a-f0-9]{24}", version):
            place = folder / ".editor" / "renders" / version
        else:
            continue
        if _is_valid_bilibili_render_dir(place):
            return version, place

    raise BilibiliPublishError("尚未找到通过校验的 B 站横屏成片，请先制作 B 站版本")


def publish_history_path(folder: Path) -> Path:
    return Path(folder) / ".editor" / "publishes" / "bilibili.json"


def load_publish_history(folder: Path) -> list[dict[str, Any]]:
    path = publish_history_path(folder)
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_bytes())
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def record_publish_receipt(folder: Path, receipt: dict[str, Any]) -> list[dict[str, Any]]:
    path = publish_history_path(folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.parent / ".bilibili.lock"
    with lock_path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        existing = load_publish_history(folder)
        updated = [receipt, *existing]
        save_json(path, updated)
        return updated


def _read_optional_json(path: Path) -> Any:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None


def _build_fallback_desc(brief: Brief, ch_label: str) -> str:
    lines = [f"{brief.date} {ch_label}速报："]
    for idx, story in enumerate(brief.stories[:6], 1):
        lines.append(f"· {idx}. {story.topic}（{story.source}）")
    return "\n".join(lines)


def build_publish_payload(
    folder: Path,
    ch_root: Path,
    *,
    channel: str = "ai",
    req: BilibiliUploadRequest | dict[str, Any] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    folder = Path(folder).resolve()
    brief_path = folder / "brief.json"
    if not brief_path.is_file():
        raise BilibiliPublishError("本期素材 brief.json 不存在")
    brief = Brief.model_validate_json(brief_path.read_bytes())
    ch_id = brief.channel or channel
    ch_obj = get_channel(ch_id)
    config = load_bilibili_config(ch_root, channel=ch_id)
    parsed_req = (
        req
        if isinstance(req, BilibiliUploadRequest)
        else BilibiliUploadRequest.model_validate(req or {})
    )

    render_version, render_place = resolve_bilibili_render(folder)
    video_path = render_place / "video.mp4"
    cover_file = render_place / "cover.jpg"
    cover_path = cover_file if cover_file.is_file() else None
    chapters_raw = _read_optional_json(render_place / "chapters.json")
    chapters = chapters_raw if isinstance(chapters_raw, list) else []

    titles_pack = _read_optional_json(folder / ".editor" / "titles.json")
    pack = titles_pack if isinstance(titles_pack, dict) else {}

    title = (parsed_req.title or "").strip()
    if not title:
        first_opt = (pack.get("titles") or [{}])[0]
        first_title = first_opt.get("title", "") if isinstance(first_opt, dict) else ""
        title = str(pack.get("selected") or first_title or "").strip()
    if not title:
        if brief.stories:
            title = f"{brief.date} {ch_obj.label_zh}：{brief.stories[0].topic}"[:80].strip()
        else:
            raise BilibiliPublishError("缺少视频标题，请先生成发布标题或手动输入标题")
    if len(title) > 80:
        raise BilibiliPublishError(f"B 站视频标题不能超过 80 字（当前 {len(title)} 字）")

    desc_mode = parsed_req.desc_mode or config.desc_mode
    include_chapters = (
        config.include_chapters
        if parsed_req.include_chapters is None
        else parsed_req.include_chapters
    )
    if parsed_req.desc is not None and parsed_req.desc.strip():
        desc = parsed_req.desc.strip()
    else:
        raw_desc = (
            pack.get("description_short") or pack.get("summary") or pack.get("description_long")
            if desc_mode == "short"
            else pack.get("description_long") or pack.get("summary") or pack.get("description_short")
        )
        desc = str(raw_desc or "").strip() or _build_fallback_desc(brief, ch_obj.label_zh)

    if include_chapters and chapters and "【章节时间轴】" not in desc:
        block = format_chapters_block(chapters)
        if block:
            candidate = f"{desc}\n\n{block}" if desc else block
            if len(candidate) <= 2000:
                desc = candidate
            else:
                remaining = 2000 - len(block) - 2
                if remaining >= 40:
                    desc = f"{desc[:remaining].rstrip()}\n\n{block}"
    if len(desc) > 2000:
        raise BilibiliPublishError(f"视频简介不能超过 2000 字（当前 {len(desc)} 字）")

    fallback_tags = ch_obj.example_tags_zh or (ch_obj.label_zh, "科技资讯")
    raw_tags = parsed_req.tags if parsed_req.tags is not None else pack.get("tags")
    tags = normalize_tags(raw_tags, fallback=fallback_tags)
    if not tags:
        raise BilibiliPublishError("至少需要 1 个视频标签")

    tid = parsed_req.tid if parsed_req.tid is not None else config.tid
    tid_v2 = parsed_req.tid_v2 if parsed_req.tid_v2 is not None else config.tid_v2
    copyright_val = (
        parsed_req.copyright if parsed_req.copyright is not None else config.copyright
    )
    source = (
        parsed_req.source if parsed_req.source is not None else config.source
    ).strip()
    if copyright_val == 2 and not source:
        raise BilibiliPublishError("转载稿件必须填写转载来源 URL 或出处")

    publish_mode = parsed_req.publish_mode or config.publish_mode
    if parsed_req.dtime is not None and parsed_req.publish_mode is None:
        publish_mode = "scheduled"
    dtime: int | None = None
    if publish_mode == "scheduled":
        if parsed_req.dtime is None or str(parsed_req.dtime).strip() == "":
            raise BilibiliPublishError("定时发布模式必须指定发布时间（晚于当前至少 4 小时）")
        dtime = parse_schedule_time(parsed_req.dtime, now=now)

    dynamic = (
        parsed_req.dynamic if parsed_req.dynamic is not None else config.dynamic_template
    ).strip()
    no_reprint = (
        config.no_reprint if parsed_req.no_reprint is None else parsed_req.no_reprint
    )
    submit = parsed_req.submit or config.submit
    line = parsed_req.line or config.line
    limit = parsed_req.limit if parsed_req.limit is not None else config.limit
    section_id = (
        parsed_req.section_id if parsed_req.section_id is not None else config.section_id
    )

    merged_extra: dict[str, Any] = {}
    for raw_extra in (config.extra_fields, parsed_req.extra_fields):
        if raw_extra:
            merged_extra.update(json.loads(raw_extra))

    history = load_publish_history(folder)
    existing_receipt = next(
        (item for item in history if item.get("render_version") == render_version),
        None,
    )

    return {
        "edition": f"{folder.parent.name}_{folder.name}",
        "channel": ch_id,
        "render_version": render_version,
        "video_path": str(video_path),
        "cover_path": str(cover_path) if cover_path else "",
        "title": title,
        "desc": desc,
        "tags": tags,
        "tid": tid,
        "tid_v2": tid_v2,
        "copyright": copyright_val,
        "source": source if copyright_val == 2 else "",
        "publish_mode": publish_mode,
        "dtime": dtime,
        "dynamic": dynamic,
        "no_reprint": bool(no_reprint),
        "include_chapters": bool(include_chapters),
        "submit": submit,
        "line": line,
        "limit": limit,
        "section_id": section_id,
        "extra_fields_dict": merged_extra,
        "existing_receipt": existing_receipt,
    }


@lru_cache(maxsize=8)
def _cached_upload_flags(binary_str: str, mtime_ns: int) -> frozenset[str]:
    del mtime_ns
    try:
        proc = subprocess.run(
            [binary_str, "upload", "--help"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return _DEFAULT_SUPPORTED_FLAGS
    if proc.returncode != 0:
        return _DEFAULT_SUPPORTED_FLAGS
    found = frozenset(_FLAG_RE.findall(proc.stdout + "\n" + proc.stderr))
    return found or _DEFAULT_SUPPORTED_FLAGS


def probe_upload_flags(binary: Path) -> set[str]:
    path = Path(binary)
    if not path.is_file():
        return set(_DEFAULT_SUPPORTED_FLAGS)
    try:
        mtime_ns = path.stat().st_mtime_ns
    except OSError:
        mtime_ns = 0
    return set(_cached_upload_flags(str(path.resolve()), mtime_ns))


def build_biliup_command(
    binary: Path,
    cookies_path: Path,
    payload: dict[str, Any],
    *,
    supported_flags: set[str] | None = None,
) -> list[str]:
    flags = (
        set(supported_flags)
        if supported_flags is not None
        else probe_upload_flags(Path(binary))
    )
    cmd = [
        str(binary),
        "-u",
        str(cookies_path),
        "upload",
    ]
    if "--submit" in flags:
        cmd.extend(["--submit", str(payload["submit"])])
    if payload.get("line") and payload["line"] != "auto" and "--line" in flags:
        cmd.extend(["--line", str(payload["line"])])
    if "--limit" in flags:
        cmd.extend(["--limit", str(payload["limit"])])
    if "--copyright" in flags:
        cmd.extend(["--copyright", str(payload["copyright"])])
    if payload["copyright"] == 2 and payload.get("source") and "--source" in flags:
        cmd.extend(["--source", str(payload["source"])])
    if "--tid" in flags:
        cmd.extend(["--tid", str(payload["tid"])])
    if payload.get("tid_v2") is not None:
        if "--tid-v2" not in flags:
            raise BilibiliPublishError("当前 biliup 版本不支持 --tid-v2 参数，请升级 biliup。")
        cmd.extend(["--tid-v2", str(payload["tid_v2"])])
    if payload.get("cover_path") and "--cover" in flags:
        cmd.extend(["--cover", str(payload["cover_path"])])
    if "--title" in flags:
        cmd.extend(["--title", str(payload["title"])])
    if payload.get("desc") and "--desc" in flags:
        cmd.extend(["--desc", str(payload["desc"])])
    if payload.get("dynamic") and "--dynamic" in flags:
        cmd.extend(["--dynamic", str(payload["dynamic"])])
    if payload.get("tags") and "--tag" in flags:
        cmd.extend(["--tag", ",".join(payload["tags"])])
    if payload.get("publish_mode") == "scheduled" and payload.get("dtime") is not None:
        if "--dtime" not in flags:
            raise BilibiliPublishError("当前 biliup 版本不支持 --dtime 定时发布参数。")
        cmd.extend(["--dtime", str(payload["dtime"])])
    if "--no-reprint" in flags and payload.get("copyright") == 1:
        cmd.extend(["--no-reprint", "1" if payload.get("no_reprint") else "0"])

    extra_dict = dict(payload.get("extra_fields_dict") or {})
    if payload.get("publish_mode") == "only_self":
        if "--is-only-self" in flags:
            cmd.extend(["--is-only-self", "1"])
        elif "--extra-fields" in flags:
            extra_dict.setdefault("is_only_self", 1)
        else:
            raise BilibiliPublishError(
                "当前 biliup 版本不支持仅自己可见参数，请升级 biliup 后重试。"
            )

    if extra_dict:
        if "--extra-fields" not in flags:
            raise BilibiliPublishError("当前 biliup 版本不支持 --extra-fields 参数。")
        cmd.extend(
            [
                "--extra-fields",
                json.dumps(extra_dict, ensure_ascii=False, separators=(",", ":")),
            ]
        )

    cmd.append(str(payload["video_path"]))
    return cmd


def diagnose_upload_error(output: str) -> str:
    clean = strip_ansi(output)
    lower = clean.lower()
    if "137022" in clean or "投稿过于频繁" in clean:
        return "触发 B 站频控（137022：投稿过于频繁），请稍后再试。"
    if "601" in clean and ("过快" in clean or "code" in lower):
        return "触发 B 站上传频控（601），请稍作休息后重试。"
    if (
        "-101" in clean
        or "未登录" in clean
        or "cookies" in lower
        or "cookie" in lower
        or "sessdata" in lower
        or "renew" in lower
    ):
        return "B 站登录态已失效或 Cookie 无效，请运行 ./studio bilibili login 重新扫码登录。"
    if "验证码" in clean or "captcha" in lower or "geetest" in lower or "风控" in clean:
        return "触发 B 站安全验证/滑块风控，请先在网页端登录 B 站完成验证或重新登录后重试。"
    if "dtime" in lower or "4小时" in clean or "定时" in clean:
        return "定时发布时间不符合 B 站要求（需晚于当前至少 4 小时，不超过 15 天）。"
    if "tid" in lower or "分区" in clean:
        return "投稿分区 ID 无效或已调整，请在投稿设置中更换分区后再试。"
    if "title" in lower and ("长" in clean or "invalid" in lower or "标题" in clean):
        return "视频标题不符合平台规范或超过 80 字限制。"
    return "biliup 投稿失败，请检查工作日志或网络状态后重试。"


def parse_upload_output(output: str) -> dict[str, str]:
    clean = strip_ansi(output)
    bv_match = _BVID_RE.search(clean)
    bvid = bv_match.group(1) if bv_match else ""
    aid_match = _AID_JSON_RE.search(clean) or _AID_TEXT_RE.search(clean)
    aid = aid_match.group(1) if aid_match else ""
    url = ""
    if bvid:
        url = f"https://www.bilibili.com/video/{bvid}"
    elif aid:
        url = f"https://www.bilibili.com/video/av{aid}"
    return {"bvid": bvid, "aid": aid, "url": url}


def _add_to_season(binary: Path, cookies_path: Path, section_id: int, vid: str) -> tuple[bool, str]:
    from pipeline_tasks import sanitize_text

    proc = subprocess.run(
        [str(binary), "-u", str(cookies_path), "season", "add", "--vid", vid, str(section_id)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if proc.returncode == 0:
        return True, ""
    raw = strip_ansi("\n".join(part for part in (proc.stdout, proc.stderr) if part)).strip()
    return False, sanitize_text(raw, max_len=240) or "加入合集小节失败"


def publish_to_bilibili(
    folder: Path,
    ch_root: Path,
    *,
    channel: str = "ai",
    req: BilibiliUploadRequest | dict[str, Any] | None = None,
    cookies_path: Path | None = None,
    binary: Path | None = None,
    use_job_progress: bool = False,
) -> dict[str, Any]:
    import job_progress
    from pipeline_tasks import sanitize_text

    parsed_req = (
        req
        if isinstance(req, BilibiliUploadRequest)
        else BilibiliUploadRequest.model_validate(req or {})
    )
    stage_ctx = job_progress.stage if use_job_progress else (lambda _name: nullcontext())

    with stage_ctx("check"):
        payload = build_publish_payload(folder, ch_root, channel=channel, req=parsed_req)
        if payload["existing_receipt"] and not parsed_req.force and not parsed_req.dry_run:
            prev_vid = payload["existing_receipt"].get("bvid") or "已有记录"
            raise BilibiliPublishError(
                f"当前成片版本已投稿至 B 站（{prev_vid}）。如需重复投稿，请勾选“强制重复投稿”或传入 --force。"
            )
        bin_path = binary or resolve_biliup_bin()
        cpath = resolve_cookies_path(cookies_path)
        if not parsed_req.dry_run:
            if not bin_path:
                raise BilibiliPublishError("未检测到 biliup，请先运行 ./studio bilibili install")
            if not cpath.is_file():
                raise BilibiliPublishError(
                    "尚未找到 B 站登录凭据，请先运行 ./studio bilibili login 扫码登录"
                )
        cmd = build_biliup_command(
            bin_path or DEFAULT_BINARY,
            cpath,
            payload,
        )

    if parsed_req.dry_run:
        return {
            "dry_run": True,
            "edition": payload["edition"],
            "channel": payload["channel"],
            "target": "bilibili",
            "payload": payload,
            "command": cmd,
        }

    output_lines: list[str] = []
    with stage_ctx("upload"):
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
        )
        assert proc.stdout is not None
        last_pct = -1
        for raw_line in proc.stdout:
            clean_line = strip_ansi(raw_line).rstrip()
            if clean_line:
                safe_line = sanitize_text(clean_line, max_len=500)
                output_lines.append(safe_line)
                print(safe_line, flush=True)
                if use_job_progress:
                    pct_match = re.search(r"(\d{1,3})%", safe_line)
                    if pct_match:
                        pct = min(100, int(pct_match.group(1)))
                        if pct >= last_pct + 10 or pct == 100:
                            last_pct = pct
                            job_progress.report("upload", note=f"上传进度 {pct}%")
        returncode = proc.wait()
        combined = "\n".join(output_lines)
        if returncode != 0:
            reason = diagnose_upload_error(combined)
            tail = sanitize_text("\n".join(output_lines[-6:]), max_len=400)
            detail = f"{reason}\n{tail}" if tail else reason
            raise BilibiliPublishError(detail)

    with stage_ctx("finalize"):
        parsed_ids = parse_upload_output(combined)
        season_added = False
        season_warning = ""
        vid = parsed_ids["bvid"] or (f"av{parsed_ids['aid']}" if parsed_ids["aid"] else "")
        if payload.get("section_id") and vid:
            season_added, season_warning = _add_to_season(
                bin_path, cpath, int(payload["section_id"]), vid
            )
            if season_warning:
                print(f"提示：加入合集小节失败（不影响已投稿稿件）：{season_warning}", flush=True)
        elif payload.get("section_id") and not vid:
            season_warning = "未从投稿输出中解析到 BV/AV 号，跳过自动加入合集。"

        receipt = {
            "target": "bilibili",
            "render_version": payload["render_version"],
            "bvid": parsed_ids["bvid"],
            "aid": parsed_ids["aid"],
            "url": parsed_ids["url"],
            "title": payload["title"],
            "tid": payload["tid"],
            "tid_v2": payload["tid_v2"],
            "publish_mode": payload["publish_mode"],
            "dtime": payload["dtime"],
            "copyright": payload["copyright"],
            "published_at": datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds"),
            "section_id": payload["section_id"],
            "season_added": season_added,
            "season_warning": season_warning,
        }
        record_publish_receipt(folder, receipt)

    return {
        "edition": payload["edition"],
        "channel": payload["channel"],
        "target": "bilibili",
        **receipt,
    }
