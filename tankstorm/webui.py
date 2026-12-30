# tankstorm-keepalive  Copyright (C) 2026 Dimlitter
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# 本程序是自由软件：你可以依据自由软件基金会发布的 GNU Affero 通用公共许可证
# （第 3 版，或你选择的任何更新版本）之条款，再分发和/或修改它。
# 本程序希望能有用，但不提供任何担保；甚至不含适销性或特定用途适用性的默示担保。
# 详见随附的 LICENSE 文件，或 <https://www.gnu.org/licenses/>。
"""订阅接口。库是本机的 city_players.db，前端是 web/dist 里的 Vue 页面。

进程只提供 HTTP。公网和 HTTPS 放在前面的 Caddy 或 Nginx，
反代到这个端口即可，证书不用装进这里。

本地软件授时走 POST /api/clock：带登录态，正文给出单调计时毫秒，
按账号有效期返回还剩多少毫秒。
"""

import base64
import json
import os
import re
import secrets
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import citydb
from .log import get_logger
from .paths import app_dir, user_path

log = get_logger()

_DIST = os.path.join(app_dir(), "web", "dist")
_COOKIE = "ts_session"
_DEVICE = "ts_device"
_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json",
    ".woff2": "font/woff2",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
}


def _invite(config: dict) -> str:
    return str((config.get("订阅") or {}).get("注册口令") or "").strip()


def _dev_login(config: dict) -> bool:
    return bool((config.get("订阅") or {}).get("测试免注册"))


def _register_open(config: dict) -> bool:
    return bool((config.get("订阅") or {}).get("开放注册"))


def _json(handler, code, obj, cookie=None):
    body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(body)))
    cookies = cookie if isinstance(cookie, (list, tuple)) else ([cookie] if cookie else [])
    for item in cookies:
        handler.send_header("Set-Cookie", item)
    handler.end_headers()
    handler.wfile.write(body)


def _cookie_token(handler) -> str:
    auth = handler.headers.get("Authorization") or ""
    scheme, _, token = auth.partition(" ")
    if scheme.lower() == "bearer" and token.strip():
        return token.strip()
    raw = handler.headers.get("Cookie") or ""
    for part in raw.split(";"):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        if k.strip() == _COOKIE:
            return v.strip()
    return ""


def _set_cookie(handler, token: str) -> str:
    secure = (handler.headers.get("X-Forwarded-Proto") or "").lower() == "https"
    bits = [f"{_COOKIE}={token}", "HttpOnly", "Path=/", "SameSite=Lax"]
    if secure:
        bits.append("Secure")
    return "; ".join(bits)


def _clear_cookie() -> str:
    return f"{_COOKIE}=; HttpOnly; Path=/; Max-Age=0; SameSite=Lax"


def _looks_ip(text: str) -> bool:
    if not text or len(text) > 64 or any(ch.isspace() for ch in text):
        return False
    if text.count(".") == 3:
        parts = text.split(".")
        return all(part.isdigit() and 0 <= int(part) <= 255 for part in parts)
    return ":" in text and all(ch in "0123456789abcdefABCDEF:." for ch in text)


def _client_ip(handler) -> str:
    """登录时服务器看到的地址。反代优先认 X-Real-IP，其次 X-Forwarded-For 的第一段。"""
    real = (handler.headers.get("X-Real-IP") or "").strip()
    if _looks_ip(real):
        return real
    forwarded = (handler.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    if _looks_ip(forwarded):
        return forwarded
    host = handler.client_address[0] if handler.client_address else ""
    return str(host or "")[:64]


def _device_of(handler):
    """这个浏览器的标记。没有就新发一个。返回 (标记, 要不要写 cookie)。"""
    raw = handler.headers.get("Cookie") or ""
    for part in raw.split(";"):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        if key.strip() != _DEVICE:
            continue
        token = value.strip()
        if 8 <= len(token) <= 64 and all(ch.isalnum() or ch in "-_" for ch in token):
            return token, False
    return secrets.token_urlsafe(12), True


def _device_cookie(handler, token: str) -> str:
    secure = (handler.headers.get("X-Forwarded-Proto") or "").lower() == "https"
    bits = [f"{_DEVICE}={token}", "HttpOnly", "Path=/", "Max-Age=31536000", "SameSite=Lax"]
    if secure:
        bits.append("Secure")
    return "; ".join(bits)


def _login_cookies(handler, token: str):
    who = citydb.user_by_token(token)
    device, fresh = _device_of(handler)
    if who:
        citydb.note_login(
            who["id"], _client_ip(handler), device,
            handler.headers.get("User-Agent") or "")
    cookies = [_set_cookie(handler, token)]
    if fresh:
        cookies.append(_device_cookie(handler, device))
    return cookies


def _read_json(handler, limit=8192):
    n = int(handler.headers.get("Content-Length") or 0)
    if n > limit:
        raise ValueError("内容太长")
    raw = handler.rfile.read(n) if n else b""
    if not raw:
        return {}
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("需要 JSON 对象")
    return data


def _pair(data):
    try:
        city_id = int(str(data.get("city_id", "")).strip())
    except (TypeError, ValueError):
        raise ValueError("城市 ID 要是数字") from None
    uid = str(data.get("uid", "")).strip()
    if city_id <= 0:
        raise ValueError("城市 ID 要大于 0")
    if not uid.isdigit() or len(uid) > 32:
        raise ValueError("UID 要是数字")
    return city_id, uid


def _account(data):
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    if not re.fullmatch(r"[A-Za-z0-9_\u4e00-\u9fff]{2,32}", username):
        raise ValueError("用户名用 2 到 32 位字母、数字或中文")
    if len(password) < 6 or len(password) > 72:
        raise ValueError("密码至少 6 位")
    return username, password


def _pending_guides(user: dict) -> list:
    """还没确认、档位对得上、并且已经绑定攻打 QQ 的那一条新功能。没绑定不推送。"""
    if not citydb.attack_qq_of(int(user.get("id") or 0)):
        return []
    tier = user.get("tier") or "初级"
    seen = set(citydb.guide_seen_ids(int(user.get("id") or 0)))
    with _FEATURE_LOCK:
        note = _feature_load()
    feature_id = f"feature-{note['push_id']}" if note["push_id"] else ""
    if not feature_id or note.get("tier") != tier or feature_id in seen:
        return []
    return [{
        "id": feature_id,
        "title": note["title"] or "新功能",
        "text": note["text"],
        "images": [f"/api/feature-img/{name}" for name in note["images"]],
    }]


def _user_out(user: dict) -> dict:
    plan = citydb.clear_settings(int(user.get("id") or 0))
    return {
        "id": user["id"],
        "username": user["username"],
        "qq_target": user["qq_target"],
        "expires_at": user.get("expires_at") or "",
        "tier": user.get("tier") or "初级",
        "remote_attack": citydb.attack_tier(user.get("tier") or ""),
        "high_tier": citydb.high_tier(user.get("tier") or ""),
        "base_war": citydb.base_tier(user.get("tier") or ""),
        "admin": bool(user.get("admin")),
        "watch_on": bool(user.get("watch_on")),
        "watch": citydb.can_watch(user),
        "soul_token_on": bool(user.get("soul_token_on")),
        "soul_token": citydb.can_soul_token(user),
        "look": citydb.look_tier(user.get("tier") or ""),
        "auto_lock": bool(user.get("auto_lock")),
        "hold_min": int(user.get("hold_min") or 0),
        "hold_all": bool(user.get("hold_all")),
        "card_max": int(user.get("card_max") if user.get("card_max") is not None else 100),
        "retreat_mode": user.get("retreat_mode") or "hops",
        "retreat_hops": int(user.get("retreat_hops") or 3),
        "retreat_city": int(user.get("retreat_city") or 0),
        "retreat_fail": bool(user.get("retreat_fail")),
        "lock_cards": int(user.get("lock_cards") if user.get("lock_cards") is not None else 3),
        "clear_mode": plan["mode"],
        "clear_from": plan["page_from"],
        "clear_to": plan["page_to"],
        "clear_wait": plan["wait_min"],
        "clear_scan": plan["scan_sec"],
        "clear_retreat_mode": plan.get("retreat_mode") or "off",
        "clear_retreat_hops": int(plan.get("retreat_hops") or 3),
        "clear_retreat_city": int(plan.get("retreat_city") or 0),
        "clear_retreat_fail": bool(plan.get("retreat_fail")),
        "clear_priority": plan["priority"],
        "clear_prio_vip": bool(plan.get("prio_vip")),
        "clear_prio_officer": bool(plan.get("prio_officer")),
        "clear_officer_only": bool(plan.get("officer_only")),
        "away_morale": int(plan.get("away_morale") if plan.get("away_morale") is not None else 100),
        "ap_card_line": int(plan.get("ap_card_line") if plan.get("ap_card_line") is not None else 500),
        "modo_cards": int(user.get("modo_cards") or 0),
        "region": int(user.get("region") or 0),
        "off_at": user.get("off_at") or "",
        "squad": citydb.can_squad(user),
    }


def _member_views() -> list:
    items = []
    for user in citydb.list_members():
        item = _user_out(user)
        item["attack_qq"] = user.get("attack_qq") or ""
        item["daily_at"] = user.get("daily_at") or ""
        cap = user.get("storm_cap", None)
        item["storm_cap"] = None if cap is None else int(cap)
        item["storm_used"] = int(user.get("storm_used") or 0)
        items.append(item)
    return items


def _drop_items_of(user_id: int) -> list:
    """这个账号要摧毁的物品。没存过就按目录全选。"""
    from . import bag_clean
    saved = citydb.drop_items_of(user_id)
    raw = saved if saved is not None else bag_clean.default_drop_ids()
    ids, why = bag_clean.normalize_drop_ids(raw)
    if why:
        return bag_clean.default_drop_ids()
    return ids


def _clean_items_of(user_id: int) -> list:
    """这个账号要清理的物品。没存过就按目录全选。"""
    from . import bag_clean
    saved = citydb.clean_items_of(user_id)
    raw = saved if saved is not None else bag_clean.default_ids()
    ids, why = bag_clean.normalize_ids(raw)
    if why:
        return bag_clean.default_ids()
    return ids


def _resource_cards_of(user_id: int) -> list:
    """这个账号要开的资源卡。没存过就按面额从小到大全开，含 1000 万。"""
    from . import fund
    saved = citydb.open_cards_of(user_id)
    raw = saved if saved is not None else fund.default_resource_ids()
    ids, why = fund.normalize_resource_ids(raw)
    if why:
        return fund.default_resource_ids()
    return ids


def _scan_view(config: dict) -> dict:
    saved = citydb.get_scan_plan()
    stored = saved is not None
    if saved is None:
        w = config.get("页范围监视") or {}
        try:
            gap = int(w.get("间隔秒") or 300)
        except (TypeError, ValueError):
            gap = 300
        ranges = []
        for item in w.get("范围") or []:
            if not isinstance(item, dict):
                continue
            try:
                city = int(item.get("城市") or 0)
            except (TypeError, ValueError):
                continue
            pages = str(item.get("页码段") or "").strip()
            if pages:
                spans, _why = citydb.parse_page_spans(pages)
            else:
                try:
                    start_page = int(item.get("起始页") or 0)
                    end_page = int(item.get("结束页"))
                except (TypeError, ValueError):
                    continue
                spans = [(start_page, end_page)] if (
                    city > 0 and start_page >= 0 and end_page >= start_page) else []
            for start_page, end_page in spans:
                if city > 0 and start_page >= 0 and end_page >= start_page:
                    ranges.append({
                        "city_id": city, "start_page": start_page, "end_page": end_page,
                    })
        saved = {
            "gap_sec": gap, "quiet_start": "", "quiet_end": "",
            "quiet": False, "ranges": ranges,
        }
    rows = citydb.collapse_scan_ranges(saved["ranges"])
    for row in rows:
        row["city_name"] = citydb.city_name(row["city_id"])
    return {
        "gap_sec": saved["gap_sec"],
        "quiet_start": saved["quiet_start"],
        "quiet_end": saved["quiet_end"],
        "quiet_now": bool(saved["quiet"]),
        "saved": stored,
        "ranges": rows,
    }


def _after_attack_submit(config, user_id: int) -> dict:
    """订单已经记在挂着的连接上。暂停中的保活解开，由这条连接接着打。不另开登录。"""
    blocked = citydb.attack_qq_blocked(user_id)
    resumed = False
    if (citydb.attack_paused(user_id) and not blocked
            and citydb.attack_in_keepalive(user_id)):
        citydb.set_attack_paused(False, user_id)
        resumed = True
    return {"login": "busy", "resumed": resumed, "scan": ""}


_SCAN_LOGIN_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) \[INFO\] 扫描号(?: QQ \d+)? (.*)$")


def _scan_login_in_file(path: str, max_bytes: int):
    """这个文件末尾最后一条扫描号记录。读不到就是没有。"""
    try:
        size = os.path.getsize(path)
    except OSError:
        return None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            if size > max_bytes:
                handle.seek(size - max_bytes)
                handle.readline()
            last = None
            for line in handle:
                matched = _SCAN_LOGIN_RE.match(line.rstrip("\n\r"))
                if matched:
                    last = (matched.group(1), matched.group(2).strip())
            return last
    except OSError:
        return None


def _tail_scan_login(path: str):
    """登录日志末尾最后一条扫描号记录。当天文件没有时，再看留下来的旧文件。"""
    last = _scan_login_in_file(path, 4_000_000)
    if last:
        return last
    folder = os.path.dirname(path) or "."
    name = os.path.basename(path)
    try:
        names = os.listdir(folder)
    except OSError:
        return None
    rotated = sorted(
        (os.path.join(folder, item) for item in names if item.startswith(name + ".")),
        reverse=True)
    for item in rotated[:14]:
        last = _scan_login_in_file(item, 4_000_000)
        if last:
            return last
    return None


def _scan_login_phase(msg: str) -> str:
    if "二维码已生成" in msg:
        return "wait"
    if "已扫码" in msg:
        return "scanned"
    if "等待手机确认" in msg or "等待手机点确认" in msg:
        return "wait"
    if "二维码已失效" in msg or "二维码已过期" in msg:
        return "expired"
    if msg.startswith("开始取二维码"):
        return "minting"
    if any(k in msg for k in ("扫码登录完成", "重新登录成功", "网页票据已保活",
                              "票据还在", "静默续期成功")):
        return "ok"
    return "other"


def _scan_accounts() -> list:
    try:
        from . import citydb
        return citydb.list_scan_accounts()
    except Exception:
        return []


def _scan_login_view() -> dict:
    """扫描号现在是否在等扫码。过期图不交给页面。"""
    last = _tail_scan_login(user_path(os.path.join("logs", "login.log")))
    qr_path = user_path("qrcode.png")
    accounts = _scan_accounts()
    waiting = any(item.get("phase") == "wait" for item in accounts)
    if not last and not waiting:
        return {"phase": "none",
                "detail": "登录日志里还没有扫描号的记录。",
                "at": "", "qr": False, "qr_at": "",
                "accounts": accounts}
    at, msg = last if last else ("", "")
    phase = _scan_login_phase(msg) if last else "none"
    mtime = 0.0
    qr_at = ""
    try:
        st = os.stat(qr_path)
        mtime = st.st_mtime
        qr_at = str(st.st_mtime_ns)
    except OSError:
        mtime = 0.0
    show = False
    if phase in ("wait", "scanned") and mtime:
        try:
            logged = datetime.strptime(at, "%Y-%m-%d %H:%M:%S").timestamp()
        except ValueError:
            logged = 0.0
        fresh = time.time() - mtime <= 150 and (not logged or mtime + 30 >= logged)
        if fresh:
            show = True
        else:
            phase = "stale"
    elif waiting and mtime and time.time() - mtime <= 150:
        phase = "wait"
        show = True
        at = ""
    elif waiting and phase in ("none", "other", "ok"):
        phase = "stale"
    detail = {
        "wait": "扫描号正在等扫码。用这个号的手机 QQ 扫下面的图。大约两分钟过期，过期后这里会换成新的。不要把图存进同一部手机的相册再扫。",
        "scanned": "手机已经扫到，请在手机 QQ 上点确认。",
        "minting": "正在出一张新的二维码。",
        "expired": "上一张已经过期，正在出新的。",
        "ok": "扫描号这会儿不在等扫码。",
        "stale": "上次的二维码已经过期，扫描进程没有换成新的。先看扫描服务是否还在跑。",
        "other": "扫描号最近没有在出二维码。",
        "none": "登录日志里还没有扫描号的记录。",
    }[phase]
    if phase == "ok":
        short = msg.split("。", 1)[0].strip()
        if short:
            detail = "扫描号这会儿不在等扫码。" + short + "。"
    return {"phase": phase, "detail": detail, "at": at,
            "qr": show, "qr_at": qr_at if show else "",
            "accounts": accounts}


_FEATURE_LOCK = threading.Lock()
_FEATURE_FILE = "feature_note.json"
_FEATURE_DIR = "feature_images"
_FEATURE_KINDS = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
}


def _feature_kind(raw: bytes) -> str:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "webp"
    return ""


_FEATURE_DRAFT = {
    "title": "军事演习",
    "tier": "高级pro",
    "text": (
        "在「活动助手」里打开「军事演习」。点「刷新场地」拉战争学院的演习场，顺序和游戏里一样，一页 10 个。"
        "等级选全部、查找留空时，页码和战争学院对得上。空场留在原来的位置。写出占领者的名字和战力。"
        "选一个人点「进攻」，打完把结果写在上面。战报按双方写出第一阶段的剩余坦克、整体血量和耗时，"
        "并按路写出第一阶段各自的战斗时间、双方火炮进阶品阶；"
        "时间轴中间断开且当时两边都还有坦克，就再写出决战耗时和最终血量。"
        "简易战报和深度解析都默认收着，点开再看表格、将领和参谋。"
        "打过的人按双方编号留下简易战报。同一对保留最近 10 场，最近一场另外留下将领和参谋。"
        "在个人中心的军事演习历史记录里看，点深度解析看这一场的详细战报。"
        "次数用完不发。停战和自己占的场不能点。本国的场可以点，服务器不让打会把原因返回来。"
        "自己占着场地时，点「撤退」。"
        "\n\n"
        "日常任务的今日进度里有「战争学院·军事演习（打低战力）」。这项开着，跑一轮时："
        "已经占着这一轮不打；次数用完不发。"
        "从低到高打战力低于 900 万的，空场、自己、本国和停战中的跳过。"
        "这一场被拒就换下一个，否则就停。一轮最多打 5 个。今日进度记 1 次。"
    ),
}


def _feature_load() -> dict:
    try:
        with open(user_path(_FEATURE_FILE), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        data = None
    if not isinstance(data, dict):
        return {
            "title": _FEATURE_DRAFT["title"],
            "text": _FEATURE_DRAFT["text"],
            "images": [],
            "push_id": 0,
            "pushed_at": "",
            "tier": _FEATURE_DRAFT["tier"],
        }
    images = []
    for name in data.get("images") or []:
        if isinstance(name, str) and re.fullmatch(r"[0-9a-f]{16}\.(png|jpg|gif|webp)", name):
            images.append(name)
    try:
        push_id = int(data.get("push_id") or 0)
    except (TypeError, ValueError):
        push_id = 0
    return {
        "title": str(data.get("title") or "")[:80],
        "text": str(data.get("text") or "")[:2000],
        "images": images[:6],
        "push_id": max(0, push_id),
        "pushed_at": str(data.get("pushed_at") or "")[:32],
        "tier": data.get("tier") if data.get("tier") in citydb.TIERS else "",
    }


def _feature_save(note: dict) -> None:
    path = user_path(_FEATURE_FILE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(note, f, ensure_ascii=False)
    os.replace(tmp, path)


def _feature_view(note: dict, admin: bool = False) -> dict:
    if not admin and not note["push_id"]:
        return {"id": 0}
    return {
        "id": note["push_id"],
        "title": note["title"],
        "text": note["text"],
        "images": [{"name": name, "url": "/api/feature-img/" + name} for name in note["images"]],
        "pushed_at": note["pushed_at"],
        "tier": note.get("tier") or "",
    }


def _feature_words(data: dict, note: dict) -> None:
    title = str(data.get("title") if "title" in data else note["title"]).strip()
    text = str(data.get("text") if "text" in data else note["text"]).strip()
    if len(title) > 80:
        raise ValueError("标题最多 80 字")
    if len(text) > 2000:
        raise ValueError("说明最多 2000 字")
    note["title"] = title
    note["text"] = text
    if "tier" not in data:
        return
    tier = str(data.get("tier") or "").strip()
    if tier not in citydb.TIERS:
        raise ValueError("会员等级只能是初级、中级、高级、高级pro、监控")
    note["tier"] = tier


def _feature_file(name: str) -> str:
    folder = os.path.realpath(user_path(_FEATURE_DIR))
    path = os.path.realpath(os.path.join(folder, name))
    if os.path.dirname(path) != folder:
        raise ValueError("没有这张图")
    return path


def _handler(config: dict):
    invite = _invite(config)
    dev_login = _dev_login(config)
    register_open = _register_open(config)

    class H(BaseHTTPRequestHandler):
        def _user(self):
            return citydb.user_by_token(_cookie_token(self))

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/api/meta":
                from . import config_platform
                _json(self, 200, {"dev_login": dev_login, "invite": bool(invite),
                                  "register": register_open,
                                  "login_platform": config_platform(config)})
                return
            if path == "/api/me":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not int(user.get("region") or 0):
                    if citydb.look_tier(user.get("tier")) and not user.get("admin"):
                        citydb.set_user_region(user["id"], 1)
                        user["region"] = 1
                    else:
                        from .socket_keepalive import schedule_region_from_login
                        schedule_region_from_login(user["id"])
                who = _user_out(user)
                who["storm_day"] = citydb.storm_rejects_day(user["id"])
                who["guides"] = _pending_guides(user)
                _json(self, 200, {"user": who, "invite": bool(invite)})
                return
            if path == "/api/regions":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                from .qzone import fetch_login_regions
                _json(self, 200, {
                    "region": int(user.get("region") or 0),
                    "items": fetch_login_regions(),
                })
                return
            if path == "/api/atk-fail":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                items, qq = citydb.list_atk_fails(user["id"])
                _json(self, 200, {"count": len(items), "qq": qq, "items": items})
                return
            if path == "/api/cities":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                try:
                    rows = citydb.list_cities()
                except Exception as exc:
                    _json(self, 500, {"error": str(exc)})
                    return
                _json(self, 200, {"items": [{"id": r[0], "name": r[1]} for r in rows]})
                return
            if path == "/api/subs":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not citydb.can_watch(user):
                    _json(self, 403, {"error": "没有监控敌人的权限"})
                    return
                try:
                    items = citydb.list_watches(user["id"])
                    counts = citydb.list_watch_counts(user["id"])
                except Exception as exc:
                    _json(self, 500, {"error": str(exc)})
                    return
                region = int(user.get("region") or 0)
                if not region:
                    from .socket_keepalive import schedule_region_from_login
                    schedule_region_from_login(user["id"])
                _json(self, 200, {"items": items, "counts": counts,
                                  "region": region})
                return
            if path == "/api/scan-plan":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not user.get("admin"):
                    _json(self, 403, {"error": "只有管理员能看扫描安排"})
                    return
                _json(self, 200, _scan_view(config))
                return
            if path == "/api/attacks":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                from . import desk
                _json(self, 200, {
                    "items": citydb.list_attack_orders(user["id"]),
                    "process": citydb.attack_status(user["id"]),
                    "storms": citydb.list_storm_rejects(user["id"]),
                    "storm_day": citydb.storm_rejects_day(user["id"]),
                    "command": desk.command_of(user["id"]) if citydb.can_squad(user) else {},
                    "squad": citydb.can_squad(user),
                })
                return
            if path == "/api/base":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not citydb.base_tier(user.get("tier") or ""):
                    _json(self, 403, {"error": "基地战需要高级pro订阅"})
                    return
                from . import bag_clean, fund
                wallet = citydb.attack_wallet(user["id"])
                _json(self, 200, {
                    "qq": citydb.attack_qq_of(user["id"]),
                    "blast": citydb.attack_blast_count(user["id"]),
                    "metal": wallet["metal"],
                    "oil": wallet["oil"],
                    "credit": wallet["credit"],
                    "pop": citydb.attack_pop(user["id"]),
                    "cards": citydb.attack_cards(user["id"]),
                    "equip_note": citydb.equip_bag_note(user["id"]),
                    "jobs": citydb.list_daily_jobs(user["id"], limit=6, kind="base"),
                    "resource_catalog": fund.resource_catalog(),
                    "resource_cards": _resource_cards_of(user["id"]),
                    "clean_catalog": bag_clean.catalog(),
                    "clean_items": _clean_items_of(user["id"]),
                    "drop_catalog": bag_clean.drop_catalog(),
                    "drop_items": _drop_items_of(user["id"]),
                })
                return
            if path == "/api/items":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                from .items_catalog import live_view
                _json(self, 200, live_view() or {"live": False})
                return
            if path == "/api/wargame/history":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                detail = citydb.member_wargame(user["id"])
                _json(self, 200, detail or {"pairs": [], "note": "还没有军事演习战报"})
                return
            if path == "/api/daily":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                from . import daily, guild
                uin = citydb.attack_qq_of(user["id"])
                switches = citydb.daily_switches(
                    user["id"], (config.get("每日任务") or {}).get("任务") or {})
                guild_level = citydb.guild_camp_level(user["id"])
                if guild_level is None:
                    raw = (config.get("公会战役") or {}).get("敌方等级")
                    guild_level = raw if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0 else 51
                _json(self, 200, {
                    "qq": uin,
                    "tasks": daily.task_board(uin, switches),
                    "jobs": citydb.list_daily_jobs(user["id"]),
                    "activity_jobs": citydb.list_daily_jobs(user["id"], kind="activity"),
                    "process": citydb.attack_status(user["id"]),
                    "stages": citydb.campaign_stages(user["id"]),
                    "schedule": citydb.daily_schedule(user["id"]),
                    "modo_at": citydb.modo_schedule(user["id"]),
                    "guild_level": guild_level,
                    "guild_thew": citydb.guild_camp_live(user["id"])["thew"],
                    "guild_score": citydb.guild_camp_live(user["id"])["score"],
                    "strike_left": citydb.strike_live(user["id"]),
                    "egg_left": citydb.egg_live(user["id"]),
                    "wargame": citydb.wargame_live(user["id"]),
                    "arena": citydb.arena_live(user["id"], "arena"),
                    "world": citydb.arena_live(user["id"], "world"),
                    "guild_tasks": citydb.guild_task_board(user["id"]),
                    "guild_catalog": guild.guild_task_catalog(),
                    "guild_accept": citydb.guild_task_accept(user["id"]),
                })
                return
            if path == "/api/admin/fighters":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not user.get("admin"):
                    _json(self, 403, {"error": "只有管理员能看全部攻打 QQ"})
                    return
                _json(self, 200, {"fighters": citydb.list_attack_fighters()})
                return
            if path == "/api/admin/desk":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not user.get("admin"):
                    _json(self, 403, {"error": "只有管理员能用指挥测试"})
                    return
                from . import desk
                from . import desk_qr
                body = desk.snapshot()
                body["qr_invite"] = desk_qr.allowed(user)
                _json(self, 200, body)
                return
            if path == "/api/admin/desk/hits":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not user.get("admin"):
                    _json(self, 403, {"error": "只有管理员能看攻打状态"})
                    return
                q = parse_qs(urlparse(self.path).query)
                def _one(key):
                    return (q.get(key) or [""])[0]
                _json(self, 200, citydb.list_desk_hits(
                    _one("team_id"), _one("page") or 1, _one("who"),
                    _one("result"), _one("q")))
                return
            if path == "/api/admin/desk/qr":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not user.get("admin"):
                    _json(self, 403, {"error": "只有管理员能用指挥测试"})
                    return
                from . import desk_qr
                if not desk_qr.allowed(user):
                    _json(self, 403, {"error": "扫码邀请需要高级pro"})
                    return
                q = parse_qs(urlparse(self.path).query)
                _json(self, 200, desk_qr.view((q.get("team_id") or ["0"])[0]))
                return
            if path == "/api/admin/desk/qr-img":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not user.get("admin"):
                    _json(self, 403, {"error": "只有管理员能用指挥测试"})
                    return
                from . import desk_qr
                if not desk_qr.allowed(user):
                    _json(self, 403, {"error": "扫码邀请需要高级pro"})
                    return
                q = parse_qs(urlparse(self.path).query)
                fp = desk_qr.qr_file(
                    (q.get("team_id") or ["0"])[0], (q.get("slot") or ["0"])[0])
                if not fp:
                    self.send_error(404)
                    return
                with open(fp, "rb") as f:
                    body = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/api/admin/desk/seats":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not user.get("admin"):
                    _json(self, 403, {"error": "只有管理员能用指挥测试"})
                    return
                from . import desk
                q = parse_qs(urlparse(self.path).query)
                _json(self, 200, desk.seats((q.get("team_id") or ["0"])[0]))
                return
            if path == "/api/desk/seats":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not citydb.can_squad(user):
                    _json(self, 403, {"error": "这个号不能用国战组队"})
                    return
                from . import desk
                _json(self, 200, desk.own_seats(user["id"]))
                return
            if path == "/api/desk/hits":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not citydb.can_squad(user):
                    _json(self, 403, {"error": "这个号不能用国战组队"})
                    return
                from . import desk
                q = parse_qs(urlparse(self.path).query)
                def _one(key):
                    return (q.get(key) or [""])[0]
                _json(self, 200, desk.own_hits(
                    user["id"], _one("page") or 1, _one("who"),
                    _one("result"), _one("q")))
                return
            if path == "/api/desk/map":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not citydb.can_squad(user):
                    _json(self, 403, {"error": "这个号不能用国战组队"})
                    return
                from . import desk
                _json(self, 200, desk.own_map(user["id"]))
                return
            if path == "/api/desk/notice":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not citydb.can_squad(user):
                    _json(self, 403, {"error": "这个号不能用国战组队"})
                    return
                from . import desk
                _json(self, 200, desk.own_notice(user["id"]))
                return
            if path == "/api/desk/setup":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not citydb.can_squad(user):
                    _json(self, 403, {"error": "这个号不能用国战组队"})
                    return
                from . import desk
                _json(self, 200, desk.setup_own(user["id"]))
                return
            if path == "/api/desk/strategy":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not citydb.can_squad(user):
                    _json(self, 403, {"error": "这个号不能用国战组队"})
                    return
                from . import desk
                q = parse_qs(urlparse(self.path).query)
                payload, why = desk.read_strategy(
                    user["id"], (q.get("user_id") or [""])[0])
                if why:
                    _json(self, 403, {"error": why})
                    return
                _json(self, 200, payload)
                return
            if path == "/api/admin/qq-log":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not user.get("admin"):
                    _json(self, 403, {"error": "只有管理员能看攻打日志"})
                    return
                query = parse_qs(self.path.split("?", 1)[1] if "?" in self.path else "")
                try:
                    detail = citydb.attack_qq_detail(
                        (query.get("qq") or [""])[0],
                        (query.get("days") or ["3"])[0])
                except ValueError as exc:
                    _json(self, 400, {"error": str(exc)})
                    return
                if detail is None:
                    _json(self, 404, {"error": "没有这个攻打 QQ"})
                    return
                _json(self, 200, detail)
                return
            if path == "/api/admin/members/wargame":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not user.get("admin"):
                    _json(self, 403, {"error": "只有管理员能看成员的对战"})
                    return
                query = parse_qs(self.path.split("?", 1)[1] if "?" in self.path else "")
                try:
                    user_id = int((query.get("user_id") or ["0"])[0])
                except (TypeError, ValueError):
                    _json(self, 400, {"error": "没有这个账号"})
                    return
                detail = citydb.member_wargame(user_id)
                if detail is None:
                    _json(self, 404, {"error": "没有这个账号"})
                    return
                _json(self, 200, detail)
                return
            if path == "/api/admin/members/logins":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not user.get("admin"):
                    _json(self, 403, {"error": "只有管理员能看登录记录"})
                    return
                query = parse_qs(self.path.split("?", 1)[1] if "?" in self.path else "")
                try:
                    user_id = int((query.get("user_id") or ["0"])[0])
                except (TypeError, ValueError):
                    _json(self, 400, {"error": "没有这个账号"})
                    return
                if not citydb.username_of(user_id):
                    _json(self, 404, {"error": "没有这个账号"})
                    return
                _json(self, 200, {"items": citydb.list_logins(user_id)})
                return
            if path == "/api/admin/members":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not user.get("admin"):
                    _json(self, 403, {"error": "只有管理员能看成员配置"})
                    return
                _json(self, 200, {"members": _member_views()})
                return
            if path == "/api/admin/scan-login":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not user.get("admin"):
                    _json(self, 403, {"error": "只有管理员能看扫描号登录"})
                    return
                _json(self, 200, _scan_login_view())
                return
            if path == "/api/admin/scan-qr":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not user.get("admin"):
                    _json(self, 403, {"error": "只有管理员能看扫描号登录"})
                    return
                if not _scan_login_view().get("qr"):
                    self.send_error(404)
                    return
                fp = user_path("qrcode.png")
                try:
                    with open(fp, "rb") as f:
                        body = f.read()
                except OSError:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/api/attack-qr":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                from .socket_keepalive import page_attack_qr_path
                fp = page_attack_qr_path(config, user["id"])
                if not os.path.isfile(fp):
                    self.send_error(404)
                    return
                with open(fp, "rb") as f:
                    body = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/api/feature":
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                if not user.get("admin"):
                    _json(self, 403, {"error": "只有管理员能看新功能配置"})
                    return
                with _FEATURE_LOCK:
                    note = _feature_load()
                _json(self, 200, _feature_view(note, admin=True))
                return
            if path.startswith("/api/feature-img/"):
                user = self._user()
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                name = path.rsplit("/", 1)[-1]
                with _FEATURE_LOCK:
                    note = _feature_load()
                if name not in note["images"]:
                    self.send_error(404)
                    return
                same = (user.get("tier") or "初级") == (note.get("tier") or "")
                if not user.get("admin") and not (note["push_id"] and same):
                    self.send_error(404)
                    return
                try:
                    with open(_feature_file(name), "rb") as f:
                        body = f.read()
                except (OSError, ValueError):
                    self.send_error(404)
                    return
                kind = name.rsplit(".", 1)[-1]
                self.send_response(200)
                self.send_header("Content-Type", _FEATURE_KINDS.get(kind, "application/octet-stream"))
                self.send_header("Cache-Control", "private, max-age=3600")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/api/pwd-lab" or path.startswith("/api/pwd-lab/"):
                self._pwd_lab_get(path)
                return
            if path == "/api/test":
                self._file("/napcat.html")
                return
            if path == "/api/attack-napcat":
                self._attack_napcat_get()
                return
            self._file(path)

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            try:
                data = _read_json(self, 2_600_000 if path == "/api/admin/feature/image" else 8192)
            except (ValueError, json.JSONDecodeError) as exc:
                _json(self, 400, {"error": str(exc) or "格式不对"})
                return
            if path == "/api/register":
                self._register(data)
                return
            if path == "/api/login":
                self._login(data)
                return
            if path == "/api/dev-login":
                if not dev_login:
                    _json(self, 404, {"error": "测试入口已关闭"})
                    return
                token = citydb.open_session("test")
                log.info("测试免注册：已以 test 登录")
                _json(self, 200, {"ok": True, "username": "test"},
                      cookie=_set_cookie(self, token))
                return
            if path == "/api/logout":
                citydb.logout_token(_cookie_token(self))
                _json(self, 200, {"ok": True}, cookie=_clear_cookie())
                return
            if path == "/api/clock":
                user = citydb.user_by_token(_cookie_token(self), allow_expired=True)
                if not user:
                    _json(self, 401, {"error": "请先登录"})
                    return
                try:
                    _json(self, 200, citydb.sync_clock(user["id"], data.get("mono_ms")))
                except ValueError as exc:
                    _json(self, 400, {"error": str(exc)})
                except Exception as exc:
                    _json(self, 500, {"error": str(exc)})
                return
            user = self._user()
            if not user:
                _json(self, 401, {"error": "请先登录"})
                return
            if path.startswith("/api/pwd-lab"):
                self._pwd_lab_post(path, data)
                return
            if path == "/api/test":
                self._api_test_post(data)
                return
            if path == "/api/attack-napcat":
                self._attack_napcat_post(data)
                return
            try:
                if path == "/api/subs":
                    if not citydb.can_watch(user):
                        _json(self, 403, {"error": "没有监控敌人的权限"})
                        return
                    region = int(user.get("region") or 0)
                    if region and region != 1:
                        raise ValueError("目前只有 1 区支持订阅敌方")
                    city_id, uid = _pair(data)
                    citydb.add_watch(user["id"], city_id, uid)
                    _json(self, 200, {"ok": True})
                elif path == "/api/subs/delete":
                    if not citydb.can_watch(user):
                        _json(self, 403, {"error": "没有监控敌人的权限"})
                        return
                    city_id, uid = _pair(data)
                    citydb.remove_watch(user["id"], city_id, uid)
                    _json(self, 200, {"ok": True})
                elif path == "/api/attacks":
                    from . import desk
                    busy = desk.squad_busy_text(user["id"])
                    if busy:
                        raise ValueError(busy)
                    if not citydb.attack_tier(user.get("tier") or ""):
                        _json(self, 403, {"error": "远程扫码攻打需要中级或高级订阅"})
                        return
                    try:
                        city_id = int(str(data.get("city_id", "")).strip())
                    except (TypeError, ValueError):
                        raise ValueError("城市 ID 要是数字") from None
                    uid = str(data.get("uid", "")).strip()
                    if city_id <= 0:
                        raise ValueError("城市 ID 要大于 0")
                    if uid and (not uid.isdigit() or len(uid) > 32):
                        raise ValueError("UID 要是数字")
                    minutes = data.get("minutes", None)
                    if minutes is not None and str(minutes).strip() != "":
                        why = citydb.set_attack_hold(user["id"], minutes)
                        if why:
                            raise ValueError(why)
                    cards = data.get("cards", None)
                    card_max = int(user.get("card_max") if user.get("card_max") is not None else 100)
                    if cards is not None and str(cards).strip() != "":
                        why = citydb.set_attack_cards(user["id"], cards)
                        if why:
                            raise ValueError(why)
                        card_max = int(str(cards).strip())
                    why = citydb.add_attack_order(user["id"], city_id, uid, cards=card_max)
                    if why:
                        raise ValueError(why)
                    followed = _after_attack_submit(config, user["id"])
                    hold_min = int(user.get("hold_min") or 0)
                    if minutes is not None and str(minutes).strip() != "":
                        hold_min = int(str(minutes).strip())
                    _json(self, 200, {"ok": True, "login": followed["login"],
                                      "resumed": followed["resumed"], "scan": followed["scan"],
                                      "hold_min": hold_min, "card_max": card_max})
                elif path == "/api/daily/schedule":
                    why = citydb.set_daily_schedule(user["id"], data.get("at"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {
                        "ok": True,
                        "schedule": citydb.daily_schedule(user["id"]),
                    })
                elif path == "/api/daily/modo-schedule":
                    why = citydb.set_modo_schedule(
                        user["id"], data.get("at"), data.get("cards"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {
                        "ok": True,
                        "modo_at": citydb.modo_schedule(user["id"]),
                        "modo_cards": citydb.modo_cards_of(user["id"]),
                    })
                elif path == "/api/daily/switch":
                    from . import daily
                    on = data.get("on")
                    if isinstance(on, str):
                        on = on.strip().lower() in ("1", "true", "on", "开")
                    else:
                        on = bool(on)
                    defaults = (config.get("每日任务") or {}).get("任务") or {}
                    why = citydb.set_daily_switch(
                        user["id"], data.get("key"), on,
                        daily.switch_keys(), defaults)
                    if why:
                        raise ValueError(why)
                    uin = citydb.attack_qq_of(user["id"])
                    switches = citydb.daily_switches(user["id"], defaults)
                    _json(self, 200, {
                        "ok": True,
                        "tasks": daily.task_board(uin, switches),
                    })
                elif path == "/api/daily/guild-accept":
                    why = citydb.set_guild_task_accept(user["id"], data.get("ids"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {
                        "ok": True,
                        "guild_accept": citydb.guild_task_accept(user["id"]),
                    })
                elif path == "/api/daily/guild-level":
                    why = citydb.set_guild_camp_level(user["id"], data.get("level"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {
                        "ok": True,
                        "guild_level": citydb.guild_camp_level(user["id"]),
                    })
                elif path == "/api/daily/cancel":
                    try:
                        job_id = int(str(data.get("id", "")).strip())
                    except (TypeError, ValueError):
                        raise ValueError("任务编号不对") from None
                    why = citydb.cancel_daily_job(user["id"], job_id)
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True})
                elif path == "/api/base/resource-cards":
                    if citydb.account_expired(user.get("expires_at") or ""):
                        raise ValueError("账号已过期")
                    if not citydb.base_tier(user.get("tier") or ""):
                        raise ValueError("基地战需要高级pro订阅")
                    from . import fund
                    ids, why = fund.normalize_resource_ids(data.get("ids"))
                    if why:
                        raise ValueError(why)
                    why = citydb.set_open_cards(user["id"], ids)
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "resource_cards": ids})
                elif path == "/api/base/clean-items":
                    if citydb.account_expired(user.get("expires_at") or ""):
                        raise ValueError("账号已过期")
                    if not citydb.base_tier(user.get("tier") or ""):
                        raise ValueError("基地战需要高级pro订阅")
                    from . import bag_clean
                    ids, why = bag_clean.normalize_ids(data.get("ids"))
                    if why:
                        raise ValueError(why)
                    why = citydb.set_clean_items(user["id"], ids)
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "clean_items": ids})
                elif path == "/api/base/drop-items":
                    if citydb.account_expired(user.get("expires_at") or ""):
                        raise ValueError("账号已过期")
                    if not citydb.base_tier(user.get("tier") or ""):
                        raise ValueError("基地战需要高级pro订阅")
                    from . import bag_clean
                    ids, why = bag_clean.normalize_drop_ids(data.get("ids"))
                    if why:
                        raise ValueError(why)
                    why = citydb.set_drop_items(user["id"], ids)
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "drop_items": ids})
                elif path == "/api/base":
                    from . import desk
                    busy = desk.squad_busy_text(user["id"])
                    if busy:
                        raise ValueError(busy)
                    if citydb.account_expired(user.get("expires_at") or ""):
                        raise ValueError("账号已过期")
                    if not citydb.base_tier(user.get("tier") or ""):
                        raise ValueError("基地战需要高级pro订阅")
                    kind = str(data.get("kind") or data.get("unit") or "blast").strip()
                    if kind not in (
                            "blast", "spread", "factory", "cards", "clean", "drop", "haoyin", "admiral", "admiral10", "agent10",
                            "box_mid", "box_high",
                            "pick_general", "pick_staff", "pick_lab", "pick_auto", "lab50", "lab10", "plant50", "auto50"):
                        raise ValueError("没有这项")
                    if kind in ("cards", "clean", "drop"):
                        params = {"ids": data.get("ids")} if "ids" in data else {}
                    elif kind == "spread":
                        params = {k: data.get(k) for k in ("x1", "y1", "x2", "y2")}
                    elif kind == "factory":
                        params = {"count": data.get("count"), "army": data.get("army")}
                    else:
                        params = {"count": data.get("count")}
                    why = citydb.enqueue_daily_job(user["id"], kind, params)
                    if why:
                        raise ValueError(why)
                    from .socket_keepalive import kick_attack_login
                    login = kick_attack_login(config, user["id"])
                    _json(self, 200, {"ok": True, "login": login})
                elif path == "/api/daily":
                    from . import desk
                    busy = desk.squad_busy_text(user["id"])
                    if busy:
                        raise ValueError(busy)
                    if citydb.account_expired(user.get("expires_at") or ""):
                        raise ValueError("账号已过期")
                    if str(data.get("kind") or "") in (
                            "strike", "egg", "wargame", "arena", "world", "wish", "soul_token", "gift", "repair_drop",
                            "soul", "badge", "donate", "tribute", "train_book", "skill_book", "stone",
                            "find_uid",
                    ) and not citydb.base_tier(user.get("tier") or ""):
                        raise ValueError("活动助手需要高级pro订阅")
                    if str(data.get("kind") or "") == "soul_token" and not citydb.can_soul_token(user):
                        _json(self, 403, {"error": "没有购买军魂领悟令的权限"})
                        return
                    why = citydb.enqueue_daily_job(user["id"], data.get("kind"), data)
                    if why:
                        raise ValueError(why)
                    from .socket_keepalive import kick_attack_login
                    login = kick_attack_login(config, user["id"])
                    _json(self, 200, {"ok": True, "login": login})
                elif path == "/api/modo":
                    from . import desk
                    busy = desk.squad_busy_text(user["id"])
                    if busy:
                        raise ValueError(busy)
                    if citydb.account_expired(user.get("expires_at") or ""):
                        raise ValueError("账号已过期")
                    why = citydb.add_modo_order(user["id"], data.get("cards"))
                    if why:
                        raise ValueError(why)
                    saved = citydb.user_by_token(_cookie_token(self)) or user
                    _json(self, 200, {
                        "ok": True, "login": "busy",
                        "modo_cards": int(saved.get("modo_cards") or 0),
                    })
                elif path == "/api/desk/team":
                    from . import desk
                    if not citydb.can_squad(user):
                        raise ValueError("这个号不能用国战组队")
                    why = desk.create_own(user["id"], data.get("country_id"), data.get("name"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "command": desk.command_of(user["id"])})
                elif path == "/api/desk/drop":
                    from . import desk
                    if not citydb.can_squad(user):
                        raise ValueError("这个号不能用国战组队")
                    why = desk.drop_own(user["id"])
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "command": desk.command_of(user["id"])})
                elif path == "/api/desk/handoff":
                    from . import desk
                    if not citydb.can_squad(user):
                        raise ValueError("这个号不能用国战组队")
                    why = desk.handoff_own(user["id"], data.get("user_id"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "command": desk.command_of(user["id"])})
                elif path == "/api/desk/accept":
                    from . import desk
                    if not citydb.can_squad(user):
                        raise ValueError("这个号不能用国战组队")
                    why = desk.set_accept(user["id"], data.get("on"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "command": desk.command_of(user["id"])})
                elif path == "/api/desk/invite":
                    from . import desk
                    if not citydb.can_squad(user):
                        raise ValueError("这个号不能用国战组队")
                    why = desk.invite_own(user["id"], data.get("username"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "command": desk.command_of(user["id"])})
                elif path == "/api/desk/kick":
                    from . import desk
                    if not citydb.can_squad(user):
                        raise ValueError("这个号不能用国战组队")
                    why = desk.kick_own(user["id"], data.get("user_id"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "command": desk.command_of(user["id"])})
                elif path == "/api/desk/name":
                    from . import desk
                    if not citydb.can_squad(user):
                        raise ValueError("这个号不能用国战组队")
                    why = desk.rename_own(user["id"], data.get("name"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "command": desk.command_of(user["id"])})
                elif path == "/api/desk/task":
                    from . import desk
                    if not citydb.can_squad(user):
                        raise ValueError("这个号不能用国战组队")
                    why = desk.set_task_own(user["id"], data.get("state"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "command": desk.command_of(user["id"])})
                elif path == "/api/desk/member-task":
                    from . import desk
                    if not citydb.can_squad(user):
                        raise ValueError("这个号不能用国战组队")
                    why = desk.set_member_hold_own(
                        user["id"], data.get("user_id"), data.get("state") == "pause")
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "command": desk.command_of(user["id"])})
                elif path == "/api/desk/self":
                    from . import desk
                    if not citydb.can_squad(user):
                        raise ValueError("这个号不能用国战组队")
                    why = desk.member_act(
                        user["id"], data.get("op"), data.get("city_id"),
                        data.get("page"), data.get("uid"), data.get("solo"),
                        data.get("again"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "command": desk.command_of(user["id"])})
                elif path == "/api/desk/command":
                    from . import desk
                    if not citydb.can_squad(user):
                        raise ValueError("这个号不能用国战组队")
                    cmd = desk.command_of(user["id"])
                    if (not cmd.get("self") and str(data.get("uid") or "").strip()
                            and not data.get("solo")):
                        raise ValueError("队员不能一起进攻")
                    why, lines = desk.lead_command(
                        user["id"], data.get("op"), data.get("city_id"),
                        data.get("user_ids"), data.get("page"),
                        data.get("uid"), data.get("solo"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {
                        "ok": True, "command": desk.command_of(user["id"]),
                        "lines": lines,
                    })
                elif path == "/api/desk/strategy":
                    from . import desk
                    if not citydb.can_squad(user):
                        raise ValueError("这个号不能用国战组队")
                    why = desk.save_strategy(user["id"], data)
                    if why:
                        raise ValueError(why)
                    payload, why = desk.read_strategy(user["id"], data.get("user_id"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "strategy": payload})
                elif path == "/api/attacks/cancel":
                    try:
                        order_id = int(str(data.get("id", "")).strip())
                    except (TypeError, ValueError):
                        raise ValueError("订单编号不对") from None
                    why = citydb.cancel_attack_order(user["id"], order_id)
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True})
                elif path == "/api/attack-login":
                    from .socket_keepalive import kick_attack_login
                    was_off = citydb.shutdown_due(user["id"])
                    login = kick_attack_login(
                        config, user["id"], claim=True,
                        platform=str(data.get("platform") or ""),
                        way=str(data.get("way") or ""))
                    out = {"ok": True, "login": login}
                    if was_off:
                        out["off_at"] = citydb.shutdown_at(user["id"])
                    _json(self, 200, out)
                elif path == "/api/attack-here":
                    why = citydb.request_attack_here(user["id"])
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True})
                elif path == "/api/camp-live":
                    why = citydb.request_camp_live(user["id"])
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True})
                elif path == "/api/base-equip":
                    if not citydb.base_tier(user.get("tier") or ""):
                        raise ValueError("基地战需要高级pro订阅")
                    why = citydb.request_equip_bag(user["id"])
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "note": citydb.equip_bag_note(user["id"])})
                elif path == "/api/attack-move":
                    if not citydb.attack_tier(user.get("tier") or ""):
                        _json(self, 403, {"error": "移动到指定城市需要中级或高级订阅"})
                        return
                    why = citydb.request_attack_move(user["id"], data.get("city_id"))
                    if why:
                        raise ValueError(why)
                    status = citydb.attack_status(user["id"])
                    _json(self, 200, {"ok": True, "move_note": status.get("move_note") or ""})
                elif path == "/api/attack-pause":
                    why = citydb.pause_attack_for(user["id"], bool(data.get("on")))
                    if why:
                        _json(self, 403, {"error": why})
                        return
                    _json(self, 200, {"ok": True, "paused": bool(data.get("on"))})
                elif path == "/api/attack-off":
                    if data.get("now"):
                        why = citydb.close_attack_now(user["id"])
                    else:
                        why = citydb.set_shutdown_at(user["id"], data.get("at"))
                    if why:
                        raise ValueError(why)
                    at = citydb.shutdown_at(user["id"])
                    _json(self, 200, {
                        "ok": True,
                        "off_at": at,
                        "due": citydb.shutdown_due(user["id"]),
                    })
                elif path == "/api/attack-hold":
                    if not citydb.attack_tier(user.get("tier") or ""):
                        _json(self, 403, {"error": "挂机保活需要中级或高级订阅"})
                        return
                    has_all = "all" in data
                    if not has_all:
                        raise ValueError("没有这项")
                    out = {"ok": True}
                    if has_all:
                        raw = data.get("all")
                        if isinstance(raw, str):
                            on = raw.strip().lower() in ("1", "true", "on", "开")
                        else:
                            on = bool(raw)
                        why = citydb.set_hold_all(user["id"], on)
                        if why:
                            raise ValueError(why)
                        out["hold_all"] = on
                        if on:
                            from .socket_keepalive import kick_attack_login
                            out["login"] = kick_attack_login(config, user["id"])
                    _json(self, 200, out)
                elif path == "/api/lock-cards":
                    if not citydb.can_watch(user):
                        _json(self, 403, {"error": "没有监控敌人的权限"})
                        return
                    if not citydb.attack_tier(user.get("tier") or ""):
                        _json(self, 403, {"error": "锁敌恢复卡限制需要中级或高级订阅"})
                        return
                    why = citydb.set_lock_cards(user["id"], data.get("cards"))
                    if why:
                        raise ValueError(why)
                    saved = citydb.user_by_token(_cookie_token(self)) or user
                    _json(self, 200, {"ok": True, "user": _user_out(saved)})
                elif path == "/api/clear-plan":
                    if not citydb.high_tier(user.get("tier") or ""):
                        _json(self, 403, {"error": "清城高级配置需要高级订阅"})
                        return
                    why = citydb.set_clear_plan(
                        user["id"], data.get("mode"), data.get("page_from"),
                        data.get("page_to"), data.get("priority"), data.get("wait_min"),
                        data.get("scan_sec"), data.get("retreat_mode"),
                        data.get("retreat_hops"), data.get("retreat_city"),
                        data.get("retreat_fail"), data.get("away_morale"),
                        data.get("prio_vip"), data.get("prio_officer"),
                        data.get("officer_only"), data.get("ap_card_line"))
                    if why:
                        raise ValueError(why)
                    saved = citydb.user_by_token(_cookie_token(self)) or user
                    _json(self, 200, {"ok": True, "user": _user_out(saved)})
                elif path == "/api/retreat":
                    if not citydb.can_watch(user):
                        _json(self, 403, {"error": "没有监控敌人的权限"})
                        return
                    if not citydb.attack_tier(user.get("tier") or ""):
                        _json(self, 403, {"error": "打完后退需要中级或高级订阅"})
                        return
                    why = citydb.set_retreat(
                        user["id"], data.get("mode"), data.get("hops"),
                        data.get("city_id"), data.get("on_fail"))
                    if why:
                        raise ValueError(why)
                    saved = citydb.user_by_token(_cookie_token(self)) or user
                    _json(self, 200, {"ok": True, "user": _user_out(saved)})
                elif path == "/api/auto-lock":
                    if not citydb.can_watch(user):
                        _json(self, 403, {"error": "没有监控敌人的权限"})
                        return
                    if not citydb.high_tier(user.get("tier") or ""):
                        _json(self, 403, {"error": "自动锁敌需要高级订阅"})
                        return
                    on = bool(data.get("on"))
                    citydb.set_auto_lock(user["id"], on)
                    queued = citydb.queue_present_locks(user["id"]) if on else 0
                    login = ""
                    if queued:
                        from .socket_keepalive import kick_attack_login
                        login = kick_attack_login(config, user["id"])
                    _json(self, 200, {"ok": True, "auto_lock": on, "queued": queued,
                                      "login": login})
                elif path == "/api/subs/skip":
                    if not user.get("admin"):
                        _json(self, 403, {"error": "只有管理员能监控敌人"})
                        return
                    if not citydb.high_tier(user.get("tier") or ""):
                        _json(self, 403, {"error": "自动索敌需要高级订阅"})
                        return
                    city_id, uid = _pair(data)
                    why, queued = citydb.set_watch_skip(
                        user["id"], city_id, uid, bool(data.get("on")))
                    if why:
                        raise ValueError(why)
                    login = ""
                    if queued:
                        from .socket_keepalive import kick_attack_login
                        login = kick_attack_login(config, user["id"])
                    _json(self, 200, {"ok": True, "skip": bool(data.get("on")),
                                      "queued": queued, "login": login})
                elif path == "/api/watch-lock":
                    if not citydb.can_watch(user):
                        _json(self, 403, {"error": "没有监控敌人的权限"})
                        return
                    if not citydb.high_tier(user.get("tier") or ""):
                        _json(self, 403, {"error": "自动索敌需要高级订阅"})
                        return
                    city_id, uid = _pair(data)
                    why = citydb.queue_watch_lock(user["id"], city_id, uid)
                    if why:
                        raise ValueError(why)
                    from .socket_keepalive import kick_attack_login
                    login = kick_attack_login(config, user["id"])
                    _json(self, 200, {"ok": True, "login": login})
                elif path == "/api/scan-plan":
                    if not user.get("admin"):
                        _json(self, 403, {"error": "只有管理员能改扫描安排"})
                        return
                    why = citydb.save_scan_plan(
                        data.get("gap_sec"), data.get("quiet_start"),
                        data.get("quiet_end"), data.get("ranges"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, _scan_view(config))
                elif path == "/api/admin/members/clear":
                    if not user.get("admin"):
                        _json(self, 403, {"error": "只有管理员能清空成员配置"})
                        return
                    try:
                        user_id = int(str(data.get("user_id", "")).strip())
                    except (TypeError, ValueError):
                        raise ValueError("账号编号不对") from None
                    why = citydb.reset_member_settings(user_id)
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "members": _member_views()})
                elif path == "/api/enemy-page":
                    if not citydb.can_page(user):
                        _json(self, 403, {"error": "没有查敌人页码的权限"})
                        return
                    city_id, uid = _pair(data)
                    _json(self, 200, citydb.enemy_page(city_id, uid))
                elif path == "/api/admin/members/watch":
                    if not user.get("admin"):
                        _json(self, 403, {"error": "只有管理员能改监控敌人权限"})
                        return
                    try:
                        user_id = int(str(data.get("user_id", "")).strip())
                    except (TypeError, ValueError):
                        raise ValueError("账号编号不对") from None
                    raw = data.get("on")
                    if isinstance(raw, str):
                        on = raw.strip().lower() in ("1", "true", "on", "开")
                    else:
                        on = bool(raw)
                    why = citydb.set_member_watch(user_id, on)
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "members": _member_views()})
                elif path == "/api/admin/members/soul-token":
                    if not user.get("admin"):
                        _json(self, 403, {"error": "只有管理员能改军魂领悟令权限"})
                        return
                    try:
                        user_id = int(str(data.get("user_id", "")).strip())
                    except (TypeError, ValueError):
                        raise ValueError("账号编号不对") from None
                    raw = data.get("on")
                    if isinstance(raw, str):
                        on = raw.strip().lower() in ("1", "true", "on", "开")
                    else:
                        on = bool(raw)
                    why = citydb.set_member_soul_token(user_id, on)
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "members": _member_views()})
                elif path == "/api/admin/members/storm-cap":
                    if not user.get("admin"):
                        _json(self, 403, {"error": "只有管理员能改超级强攻拒绝上限"})
                        return
                    try:
                        user_id = int(str(data.get("user_id", "")).strip())
                    except (TypeError, ValueError):
                        raise ValueError("账号编号不对") from None
                    why = citydb.set_storm_cap(user_id, data.get("cap"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "members": _member_views()})
                elif path == "/api/admin/members/expiry":
                    if not user.get("admin"):
                        _json(self, 403, {"error": "只有管理员能改成员有效期"})
                        return
                    try:
                        user_id = int(str(data.get("user_id", "")).strip())
                    except (TypeError, ValueError):
                        raise ValueError("账号编号不对") from None
                    why = citydb.apply_member_expiry(
                        user_id, data.get("action"), data.get("expires_at"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "members": _member_views()})
                elif path == "/api/admin/members/tier":
                    if not user.get("admin"):
                        _json(self, 403, {"error": "只有管理员能改会员等级"})
                        return
                    try:
                        user_id = int(str(data.get("user_id", "")).strip())
                    except (TypeError, ValueError):
                        raise ValueError("账号编号不对") from None
                    why = citydb.set_member_tier(user_id, data.get("tier"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "members": _member_views()})
                elif path == "/api/admin/members/create":
                    if not user.get("admin"):
                        _json(self, 403, {"error": "只有管理员能创建账号"})
                        return
                    why = citydb.admin_create_member(
                        data.get("username"), data.get("password"),
                        data.get("tier"), data.get("expires_at"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "members": _member_views()})
                elif path == "/api/admin/members/delete":
                    if not user.get("admin"):
                        _json(self, 403, {"error": "只有管理员能删除账号"})
                        return
                    try:
                        user_id = int(str(data.get("user_id", "")).strip())
                    except (TypeError, ValueError):
                        raise ValueError("账号编号不对") from None
                    why = citydb.delete_member(user_id, user.get("id") or 0)
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "members": _member_views()})
                elif path == "/api/admin/members/password":
                    if not user.get("admin"):
                        _json(self, 403, {"error": "只有管理员能改成员密码"})
                        return
                    try:
                        user_id = int(str(data.get("user_id", "")).strip())
                    except (TypeError, ValueError):
                        raise ValueError("账号编号不对") from None
                    keep = _cookie_token(self) if user_id == int(user.get("id") or 0) else ""
                    why = citydb.change_password(
                        user_id, "", data.get("password"),
                        keep_token=keep, reset=True)
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "members": _member_views()})
                elif path == "/api/atk-fail/reset":
                    uid = str(data.get("uid") or "").strip()
                    if uid:
                        had, name, why = citydb.reset_atk_fail_uid(user["id"], uid)
                        if why:
                            raise ValueError(why)
                        _json(self, 200, {
                            "ok": True, "removed": 1 if had else 0,
                            "uid": uid, "name": name,
                        })
                    else:
                        removed, why = citydb.reset_atk_fail(user["id"])
                        if why:
                            raise ValueError(why)
                        _json(self, 200, {"ok": True, "removed": removed})
                elif path == "/api/guide/seen":
                    if not citydb.attack_qq_of(user["id"]):
                        raise ValueError("还没绑定攻打 QQ")
                    guide_id = str(data.get("id") or "").strip()
                    tier = user.get("tier") or "初级"
                    with _FEATURE_LOCK:
                        note = _feature_load()
                    feature_id = f"feature-{note['push_id']}" if note["push_id"] else ""
                    if guide_id != feature_id or (note.get("tier") or "") != tier:
                        raise ValueError("没有这条说明")
                    why = citydb.mark_guide_seen(user["id"], guide_id)
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True, "guides": _pending_guides(user)})
                elif path == "/api/password":
                    why = citydb.change_password(
                        user["id"], data.get("current"), data.get("password"),
                        keep_token=_cookie_token(self))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, {"ok": True})
                elif path == "/api/region":
                    from .qzone import fetch_login_regions
                    try:
                        face = int(str(data.get("region", "")).strip())
                    except (TypeError, ValueError):
                        raise ValueError("区号不对") from None
                    items = fetch_login_regions()
                    if not items:
                        raise ValueError("没有区服列表")
                    if face not in {int(it.get("id") or 0) for it in items}:
                        raise ValueError("这个区进不去")
                    citydb.set_user_region(user["id"], face)
                    _json(self, 200, {"ok": True, "region": face})
                elif path == "/api/push":
                    qq_target = str(data.get("qq_target", "")).strip()
                    if qq_target and (not qq_target.isdigit() or not 5 <= len(qq_target) <= 12):
                        raise ValueError("QQ 号要是 5 到 12 位数字")
                    citydb.save_push(user["id"], qq_target)
                    _json(self, 200, {"ok": True})
                elif path == "/api/admin/feature":
                    if not user.get("admin"):
                        _json(self, 403, {"error": "只有管理员能改新功能"})
                        return
                    with _FEATURE_LOCK:
                        note = _feature_load()
                        _feature_words(data, note)
                        _feature_save(note)
                    _json(self, 200, _feature_view(note, admin=True))
                elif path == "/api/admin/feature/push":
                    if not user.get("admin"):
                        _json(self, 403, {"error": "只有管理员能推送新功能"})
                        return
                    with _FEATURE_LOCK:
                        note = _feature_load()
                        _feature_words(data, note)
                        if note.get("tier") not in citydb.TIERS:
                            raise ValueError("先选这一条给哪一档会员看")
                        if not note["title"] and not note["text"] and not note["images"]:
                            raise ValueError("先写标题、说明，或上传一张图")
                        note["push_id"] += 1
                        note["pushed_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
                        _feature_save(note)
                    _json(self, 200, _feature_view(note, admin=True))
                elif path == "/api/admin/feature/image":
                    if not user.get("admin"):
                        _json(self, 403, {"error": "只有管理员能上传新功能图片"})
                        return
                    blob = str(data.get("data") or "").strip()
                    if blob.startswith("data:") and "," in blob[:80]:
                        blob = blob.split(",", 1)[1]
                    try:
                        raw = base64.b64decode(blob, validate=False)
                    except (ValueError, TypeError):
                        raise ValueError("图片数据不对") from None
                    if len(raw) > 1_800_000:
                        raise ValueError("图片太大，请换一张小一点的")
                    kind = _feature_kind(raw)
                    if not kind:
                        raise ValueError("只收 png、jpg、gif、webp")
                    name = secrets.token_hex(8) + "." + kind
                    with _FEATURE_LOCK:
                        note = _feature_load()
                        if len(note["images"]) >= 6:
                            raise ValueError("最多 6 张图")
                        folder = user_path(_FEATURE_DIR)
                        os.makedirs(folder, exist_ok=True)
                        with open(os.path.join(folder, name), "wb") as f:
                            f.write(raw)
                        note["images"].append(name)
                        _feature_save(note)
                    _json(self, 200, _feature_view(note, admin=True))
                elif path == "/api/admin/feature/image/delete":
                    if not user.get("admin"):
                        _json(self, 403, {"error": "只有管理员能删新功能图片"})
                        return
                    name = str(data.get("name") or "")
                    with _FEATURE_LOCK:
                        note = _feature_load()
                        if name not in note["images"]:
                            raise ValueError("没有这张图")
                        note["images"] = [item for item in note["images"] if item != name]
                        _feature_save(note)
                    try:
                        os.remove(_feature_file(name))
                    except OSError:
                        pass
                    _json(self, 200, _feature_view(note, admin=True))
                elif path == "/api/admin/desk/qr":
                    if not user.get("admin"):
                        _json(self, 403, {"error": "只有管理员能用指挥测试"})
                        return
                    from . import desk_qr
                    if not desk_qr.allowed(user):
                        _json(self, 403, {"error": "扫码邀请需要高级pro"})
                        return
                    why = desk_qr.start(config, data.get("team_id"), data.get("slot"))
                    if why:
                        raise ValueError(why)
                    _json(self, 200, desk_qr.view(data.get("team_id")))
                elif path == "/api/admin/desk":
                    if not user.get("admin"):
                        _json(self, 403, {"error": "只有管理员能用指挥测试"})
                        return
                    from . import desk
                    action = str(data.get("action") or "")
                    lines = []
                    if action == "team":
                        why = desk.create_team(
                            data.get("organizer_id"), data.get("country_id"), data.get("name"))
                    elif action == "rename":
                        why = desk.rename_team(data.get("team_id"), data.get("name"))
                    elif action == "drop":
                        why = desk.drop_team(data.get("team_id"))
                    elif action == "invite":
                        why = desk.invite(data.get("team_id"), data.get("username"))
                    elif action == "kick":
                        why = desk.kick(data.get("team_id"), data.get("user_id"))
                    elif action == "task":
                        why = desk.set_task(data.get("team_id"), data.get("state"))
                    elif action == "member-task":
                        why = desk.set_member_hold(
                            data.get("team_id"), data.get("user_id"),
                            data.get("state") == "pause")
                    elif action == "command":
                        why, lines = desk.order(
                            data.get("team_id"), data.get("op"), data.get("city_id"),
                            data.get("user_ids"), data.get("page"),
                            data.get("uid"), user["id"], data.get("solo"))
                    elif action == "supply":
                        why = desk.set_member_supply(
                            data.get("team_id"), data.get("user_id"),
                            data.get("cards"), data.get("away_morale"))
                    else:
                        why = "没有这个操作"
                    if why:
                        raise ValueError(why)
                    from . import desk_qr
                    body = desk.snapshot()
                    body["lines"] = lines
                    body["qr_invite"] = desk_qr.allowed(user)
                    _json(self, 200, body)
                else:
                    self.send_error(404)
            except ValueError as exc:
                _json(self, 400, {"error": str(exc)})
            except Exception as exc:
                _json(self, 500, {"error": str(exc)})

        def _register(self, data):
            if not register_open:
                _json(self, 403, {"error": "注册已关闭"})
                return
            try:
                username, password = _account(data)
            except ValueError as exc:
                _json(self, 400, {"error": str(exc)})
                return
            if invite and not secrets.compare_digest(str(data.get("invite", "")), invite):
                _json(self, 403, {"error": "注册口令不对"})
                return
            uid = citydb.create_user(username, password)
            if uid is None:
                _json(self, 409, {"error": "这个用户名已经有了"})
                return
            token = citydb.login_user(username, password)
            _json(self, 200, {"ok": True}, cookie=_login_cookies(self, token))

        def _login(self, data):
            try:
                username, password = _account(data)
            except ValueError as exc:
                _json(self, 400, {"error": str(exc)})
                return
            token = citydb.login_user(username, password)
            if token is False:
                _json(self, 403, {"error": "账号已过期"})
                return
            if not token:
                _json(self, 401, {"error": "用户名或密码不对"})
                return
            _json(self, 200, {"ok": True}, cookie=_login_cookies(self, token))

        def _attack_napcat_user(self):
            user = self._user()
            if not user:
                _json(self, 401, {"error": "请先登录"})
                return None
            if not user.get("admin"):
                _json(self, 403, {"error": "只有管理员能测攻打号 NapCat"})
                return None
            return user

        def _attack_napcat_get(self):
            from .qq_login import list_attack_napcat
            user = self._attack_napcat_user()
            if not user:
                return
            try:
                _json(self, 200, list_attack_napcat(config, citydb.list_attack_fighters()))
            except Exception as exc:
                _json(self, 500, {"error": str(exc)})

        def _attack_napcat_post(self, data):
            from .qq_login import probe_attack_napcat
            from .socket_keepalive import attack_worker_alive
            user = self._attack_napcat_user()
            if not user:
                return
            data = data or {}
            uin = str(data.get("qq") or "").strip()
            try:
                result = probe_attack_napcat(
                    config, uin,
                    api=str(data.get("地址") or data.get("api") or ""),
                    token=str(data.get("Token") if data.get("Token") is not None else data.get("token") or ""),
                    platform=str(data.get("平台") or data.get("platform") or ""),
                    apply=bool(data.get("apply") or data.get("写入")),
                    worker=attack_worker_alive(uin),
                )
            except Exception as exc:
                _json(self, 500, {"error": str(exc)})
                return
            _json(self, 200, result)

        def _api_test_post(self, data):
            from .qq_login import attack_napcat_webui, list_attack_napcat, napcat_login_qr
            from .socket_keepalive import napcat_webui_for_user
            user = self._user()
            if not user:
                _json(self, 401, {"error": "请先登录"})
                return
            data = data or {}
            action = str(data.get("action") or data.get("动作") or "cookies").strip().lower()
            if action in ("qr", "status", "二维码", "状态"):
                web, web_token = napcat_webui_for_user(config, user["id"])
                uin = ""
                if user.get("admin"):
                    uin = str(data.get("qq") or "").strip()
                    cfg_web, cfg_token = attack_napcat_webui(config, uin)
                    if cfg_web:
                        web, web_token = cfg_web, cfg_token
                    typed_web = str(data.get("界面") or data.get("web") or "").strip()
                    typed_token = data.get("界面Token")
                    if typed_token is None:
                        typed_token = data.get("web_token")
                    if typed_web:
                        web = typed_web.rstrip("/")
                    if str(typed_token or "").strip():
                        web_token = str(typed_token).strip()
                try:
                    _json(self, 200, napcat_login_qr(web, web_token, uin))
                except Exception as exc:
                    _json(self, 500, {"error": str(exc)})
                return
            admin = self._attack_napcat_user()
            if not admin:
                return
            if action in ("list", "列表"):
                try:
                    _json(self, 200, list_attack_napcat(config, citydb.list_attack_fighters()))
                except Exception as exc:
                    _json(self, 500, {"error": str(exc)})
                return
            if action in ("logs", "日志"):
                from .log import napcat_log_tail
                from .napcat_up import napcat_console_lines, napcat_own_logs
                uin = "".join(ch for ch in str(data.get("qq") or "") if ch.isdigit())
                try:
                    _json(self, 200, {
                        "qq": uin,
                        "lines": napcat_log_tail(uin),
                        "files": napcat_own_logs(uin),
                        "console": napcat_console_lines(uin),
                        "app_log": f"logs/napcat/{uin}.log" if uin else "",
                        "own_dir": f"napcat/{uin}/logs" if uin else "",
                    })
                except Exception as exc:
                    _json(self, 500, {"error": str(exc)})
                return
            if action in ("up", "起"):
                from .napcat_up import ensure_napcat
                try:
                    result = ensure_napcat(
                        str(data.get("qq") or "").strip(),
                        username=str(data.get("username") or data.get("用户") or "").strip(),
                        config=config,
                    )
                except Exception as exc:
                    _json(self, 500, {"error": str(exc)})
                    return
                _json(self, 200, result)
                return
            self._attack_napcat_post(data)

        def _pwd_lab_user(self):
            user = self._user()
            if not user:
                _json(self, 401, {"error": "请先登录"})
                return None
            if not user.get("admin"):
                _json(self, 403, {"error": "只有管理员能用密码登录测试页"})
                return None
            return user

        def _pwd_lab_get(self, path):
            from . import pwd_lab
            user = self._pwd_lab_user()
            if not user:
                return
            try:
                if path == "/api/pwd-lab":
                    _json(self, 200, pwd_lab.snapshot(user["id"]))
                    return
                if path == "/api/pwd-lab/accounts":
                    _json(self, 200, {"items": pwd_lab.account_tickets()})
                    return
            except Exception as exc:
                _json(self, 500, {"error": str(exc)})
                return
            self.send_error(404)

        def _pwd_lab_post(self, path, data):
            from . import pwd_lab
            user = self._pwd_lab_user()
            if not user:
                return
            try:
                if path == "/api/pwd-lab/login":
                    _json(self, 200, pwd_lab.login(user["id"], data))
                    return
                if path == "/api/pwd-lab/sms":
                    _json(self, 200, pwd_lab.send_sms(user["id"]))
                    return
                if path == "/api/pwd-lab/check":
                    _json(self, 200, pwd_lab.check(user["id"]))
                    return
                if path == "/api/pwd-lab/clear":
                    _json(self, 200, pwd_lab.clear(user["id"]))
                    return
            except Exception as exc:
                _json(self, 500, {"error": str(exc)})
                return
            self.send_error(404)

        def _file(self, path):
            if path == "/":
                path = "/index.html"
            elif path in ("/admin", "/admin/"):
                path = "/admin.html"
            elif path in ("/pwd-lab", "/pwd-lab/", "/qr-lab", "/qr-lab/"):
                path = "/pwd-lab.html"
            elif path in ("/napcat", "/napcat/"):
                self.send_response(302)
                self.send_header("Location", "/api/test")
                self.end_headers()
                return
            elif path in ("/mark", "/mark/", "/mark.html"):
                user = self._user()
                if not user or not user.get("admin"):
                    self.send_error(404)
                    return
                path = "/mark.html"
            rel = os.path.normpath(path.lstrip("/"))
            if rel.startswith(".."):
                self.send_error(404)
                return
            full = os.path.join(_DIST, rel)
            if not os.path.isfile(full):
                if path.startswith("/admin") or path.startswith("/pwd-lab") or path.startswith("/qr-lab") or path.startswith("/napcat") or path.startswith("/mark"):
                    self.send_error(404)
                    return
                full = os.path.join(_DIST, "index.html")
                if not os.path.isfile(full):
                    body = ("前端还没构建。在仓库根目录执行 bash update_tankstorm.sh"
                            ).encode("utf-8")
                    self.send_response(503)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
            ext = os.path.splitext(full)[1].lower()
            with open(full, "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", _TYPES.get(ext, "application/octet-stream"))
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *args):
            return

    return H


def _announce(host, port, config):
    log.info("订阅接口 http://%s:%d/    库 %s", host, port, citydb.DB_FILE)
    log.info("本进程只提供 HTTP。公网 HTTPS 用 Caddy 或 Nginx 反代到 %s:%d", host, port)
    if _register_open(config) and host not in ("127.0.0.1", "localhost") and not _invite(config):
        log.warning("注册口令是空的，公网上任何人都能注册。填 config「订阅.注册口令」")
    if not _register_open(config):
        log.info("注册已关闭。添加账号：python3 web.py --add-user 用户名 --password 密码 --expires 2026-12-31 --tier 中级")
        log.info("改订阅档：python3 web.py --set-tier 用户名 初级|中级|高级|高级pro|监控。中级及以上可提交远程扫码攻打。自动索敌、自动锁敌和清城高级配置要高级或高级pro。活动助手和基地战只要高级pro。公会战役从初级就能用。监控不绑定攻打 QQ，进来可以查敌人页码和监控敌人")
        log.info("扫描安排：python3 web.py --set-admin 用户名 开。该账号登录后打开 /admin。扫描安排和扫描号登录二维码都在「扫描号」一栏")
    log.info("密码登录测试页：/pwd-lab（只要管理员。独立票据，不绑攻打号）")
    log.info("截图显形：/mark（只要管理员。把手机或电脑截图放进去，用蓝色掩膜读出账号）")
    log.info("攻打号 NapCat 测试：/api/test（只要管理员。登录二维码和 get_cookies，不收发消息）")
    log.info("给攻打号起 NapCat：python3 web.py --napcat QQ号。一台容器一个号，地址和 Token 写入 config.local.json")
    log.info("软件授时：登录后 POST /api/clock，正文 mono_ms 为单调计时毫秒，返回会员剩余时间")
    if _dev_login(config):
        log.warning("测试免注册已打开：POST /api/dev-login 会直接以 test 登录。正式对外前关掉「订阅.测试免注册」")

    def warm():
        try:
            citydb.ensure_catalog()
        except Exception as exc:
            log.info("城市目录暂不可用：%s", exc)

    threading.Thread(target=warm, name="city-catalog", daemon=True).start()


def _server(host, port, config):
    class _HTTP(ThreadingHTTPServer):
        allow_reuse_address = True

    httpd = _HTTP((host, int(port)), _handler(config or {}))
    httpd.daemon_threads = True
    return httpd


def start(host="0.0.0.0", port=8765, config=None):
    """给保活进程挂一个后台接口。进程退出时一起停。"""
    httpd = _server(host, port, config)
    threading.Thread(target=httpd.serve_forever, name="city-web",
                     daemon=True).start()
    _announce(host, port, config or {})
    return httpd


def _wake_attack_orders(config) -> None:
    """主进程：每个已绑定的攻打 QQ 各看一条线程。有日常、还在挂机、开了全天候，或有一单正在打、线程不在时拉起。"""
    from .socket_keepalive import attack_worker_alive, kick_attack_login

    gap = threading.Event()
    noted = set()
    while not gap.wait(5):
        try:
            citydb.shelve_due_accounts()
            from . import desk
            desk.end_idle_teams()
            task_switches = ((config or {}).get("每日任务") or {}).get("任务")
            citydb.enqueue_due_daily_jobs(task_switches)
            citydb.enqueue_due_friday_guild_camp(task_switches)
            citydb.enqueue_due_modo_orders()
            users = citydb.users_needing_attack()
        except Exception:
            log.info("自动拉起攻打没成", exc_info=True)
            continue
        for user_id in users:
            try:
                uin = citydb.attack_qq_of(user_id)
                if not uin:
                    if user_id not in noted:
                        log.info("登录账号 %s 还有订单，攻打 QQ 还没绑到这个人，不自动扫码",
                                 citydb.username_of(user_id))
                        noted.add(user_id)
                    continue
                # 进程刚停时，库里的心跳可能还新鲜。线程不在就要拉起，不能当成还在跑。
                citydb.attack_status(user_id)
                if attack_worker_alive(uin):
                    noted.discard(user_id)
                    continue
                if citydb.unbound_login_waiting():
                    continue
                login = kick_attack_login(config, user_id, claim=False)
            except SystemExit:
                log.error("攻打号配置有误，网页不再自动拉起")
                return
            except Exception:
                log.info("自动拉起攻打没成", exc_info=True)
                continue
            if login in ("taken", "no_account", "unbound"):
                if user_id not in noted:
                    if login == "taken":
                        log.error("登录账号 %s 的订单不能用别人的攻打号",
                                  citydb.username_of(user_id))
                    elif login == "unbound":
                        log.error("登录账号 %s 还没绑定攻打号",
                                  citydb.username_of(user_id))
                    else:
                        log.error("登录账号 %s 有攻打订单，但没有可绑定的攻打号",
                                  citydb.username_of(user_id))
                noted.add(user_id)
                continue
            noted.discard(user_id)
            if login in ("started", "qr"):
                log.info("攻打进程不在，已按订单拉起")


def serve(host="0.0.0.0", port=8765, config=None) -> int:
    try:
        from .socket_keepalive import install_login_refresh
        install_login_refresh()
    except Exception:
        log.exception("退出时刷新网页票据没挂上，网页继续开")
    httpd = _server(host, port, config)
    _announce(host, port, config or {})
    threading.Thread(
        target=_wake_attack_orders, args=(config or {},),
        name="attack-wake", daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        log.info("订阅接口已停止")
    finally:
        httpd.server_close()
    return 0
