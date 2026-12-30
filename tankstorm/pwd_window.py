# tankstorm-keepalive  Copyright (C) 2026 Dimlitter
# SPDX-License-Identifier: AGPL-3.0-or-later
"""单独的密码登录窗口。滑块和密码提交都在这个窗口里，不碰日常浏览器。"""

import base64
import json
import os
import random
import re
import socket
import struct
import subprocess
import time
import urllib.parse

import requests

from . import paths
from .log import get_logger
from .qq_login import (DEVICE_COOKIES, PTLOGIN_DOMAIN, _js_string_bytes,
                       encrypt_pt_password)

log = get_logger()

WINDOW_START_SEC = 15
PAGE_WAIT_SEC = 20
SLIDER_WAIT_SEC = 180
PAGE_MISS_LIMIT = 3
WINDOW_WIDTH = 440
WINDOW_HEIGHT = 680
KILL_WAIT_SEC = 3
DEBUG_POLL_SEC = 0.25
WINDOW_CLOSED = "登录窗口已关闭，请重新登录"

_SLIDER_HTML = """<!DOCTYPE html>
<meta charset="utf-8">
<title>滑动验证</title>
<p id="m">请在这个窗口里完成滑动。不要换到平时的浏览器，否则设备对不上。</p>
<script src="https://ssl.captcha.qq.com/TCaptcha.js"></script>
<script>
function done(res) {
  var ticket = res && res.ticket;
  var randstr = res && (res.randstr || res.randStr);
  if (res && res.ret === 0 && ticket && randstr) {
    fetch("/ticket", {method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify({ticket: ticket, randstr: randstr})})
      .then(function(){ document.getElementById("m").textContent = "验证完成，可以回到程序。"; });
    return;
  }
  if (res && res.ret === 2) return;
  document.getElementById("m").textContent =
    (res && (res.errorMessage || res.errMessage)) || "滑动验证没过";
}
var cap = new TencentCaptcha(%(aid)s, done, {
  sid: %(sid)s, uin: %(uin)s, type: "popup", enableAged: true});
cap.show();
</script>
"""


def _browser_exe() -> str:
    """独立窗口优先用 Edge，免得附着到正在开着的 Chrome 上。"""
    pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
    pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", "")
    names = (r"Microsoft\Edge\Application\msedge.exe",
             r"Google\Chrome\Application\chrome.exe")
    for base in (pf86, pf, local):
        if not base:
            continue
        for name in names:
            path = os.path.join(base, name)
            if os.path.isfile(path):
                return path
    return ""


def _kill_profile(profile: str) -> None:
    if not profile or not os.path.isdir(profile):
        return
    env = os.environ.copy()
    env["PWD_BROWSER_PROFILE"] = os.path.normcase(profile)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "$m=$env:PWD_BROWSER_PROFILE; "
             "Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | "
             "Where-Object { $_.CommandLine -and $_.CommandLine.ToLower().Contains($m.ToLower()) } | "
             "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"],
            env=env, timeout=30, creationflags=flags,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        pass


class _Ws:
    """只够跟本机浏览器调试端口说话。"""

    def __init__(self, url: str):
        u = urllib.parse.urlparse(url)
        self.sock = socket.create_connection((u.hostname, u.port), 10)
        key = base64.b64encode(os.urandom(16)).decode()
        path = u.path or "/"
        if u.query:
            path += "?" + u.query
        req = (f"GET {path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\n"
               "Upgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode())
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise OSError("调试端口握手失败")
            data += chunk
        head, rest = data.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise OSError("调试端口拒绝连接")
        self._buf = rest

    def send_text(self, text: str) -> None:
        payload = text.encode()
        n = len(payload)
        mask = os.urandom(4)
        if n < 126:
            header = bytes([0x81, 0x80 | n])
        elif n < 65536:
            header = bytes([0x81, 0xFE]) + struct.pack("!H", n)
        else:
            header = bytes([0x81, 0xFF]) + struct.pack("!Q", n)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        self.sock.sendall(header + mask + masked)

    def recv_text(self, timeout: float) -> str:
        self.sock.settimeout(max(0.2, timeout))
        while True:
            opcode, data = self._frame()
            if opcode == 0x1:
                return data.decode("utf-8", "replace")
            if opcode == 0x8:
                raise OSError("调试连接已关闭")
            if opcode == 0x9:
                self._pong(data)

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass

    def _exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise OSError("调试连接中断")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _frame(self):
        parts = []
        opcode = None
        while True:
            h = self._exact(2)
            op, fin, ln = h[0] & 0x0F, h[0] & 0x80, h[1] & 0x7F
            if ln == 126:
                ln = struct.unpack("!H", self._exact(2))[0]
            elif ln == 127:
                ln = struct.unpack("!Q", self._exact(8))[0]
            if h[1] & 0x80:
                mask = self._exact(4)
                raw = bytes(b ^ mask[i & 3] for i, b in enumerate(self._exact(ln)))
            else:
                raw = self._exact(ln)
            if op in (0x8, 0x9) and fin:
                return op, raw
            if opcode is None:
                opcode = op
            parts.append(raw)
            if fin:
                return opcode or 0x1, b"".join(parts)

    def _pong(self, data: bytes) -> None:
        n = len(data)
        mask = os.urandom(4)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(data))
        header = bytes([0x8A, 0x80 | n]) if n < 126 else bytes([0x8A, 0xFE]) + struct.pack("!H", n)
        self.sock.sendall(header + mask + masked)


class _Cdp:
    def __init__(self, ws: _Ws):
        self.ws = ws
        self.n = 0

    def call(self, method: str, params=None, timeout: float = 20):
        self.n += 1
        i = self.n
        self.ws.send_text(json.dumps({"id": i, "method": method, "params": params or {}}))
        end = time.time() + timeout
        while time.time() < end:
            msg = json.loads(self.ws.recv_text(end - time.time()))
            if msg.get("id") != i:
                continue
            if msg.get("error"):
                raise OSError(msg["error"].get("message") or method)
            return msg.get("result") or {}
        raise TimeoutError(method)


class LoginWindow:
    """单独的 Edge/Chrome 配置。滑块和密码提交都在这个窗口里。"""

    def __init__(self, appid: str):
        self.proc = None
        self.ws = None
        self.cdp = None
        self.httpd = None
        self.dbg_port = 0
        self._page_miss = 0
        self.box = {}
        self.page = {"aid": str(appid), "sid": "", "uin": ""}
        self.profile = paths.user_path("pwd_browser")

    def gone(self) -> bool:
        if not self.dbg_port:
            return False
        try:
            rows = requests.get(
                f"http://127.0.0.1:{self.dbg_port}/json/list", timeout=1).json()
        except requests.ConnectionError:
            self._page_miss += 1
            return self._page_miss >= PAGE_MISS_LIMIT
        except requests.RequestException:
            return False
        if any(r.get("type") == "page" for r in rows):
            self._page_miss = 0
            return False
        self._page_miss += 1
        return self._page_miss >= PAGE_MISS_LIMIT

    def _raise_if_closed(self) -> None:
        if self.gone():
            raise OSError(WINDOW_CLOSED)

    def start(self) -> str:
        import http.server
        import threading

        exe = _browser_exe()
        if not exe:
            return "没有找到 Edge 或 Chrome，打不开独立登录窗口"
        os.makedirs(self.profile, exist_ok=True)
        _kill_profile(self.profile)
        box, page = self.box, self.page

        class _H(http.server.BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                return

            def do_GET(self):
                path = self.path.split("?", 1)[0]
                if path == "/slide":
                    body = _SLIDER_HTML % {
                        "aid": json.dumps(str(page["aid"])),
                        "sid": json.dumps(str(page["sid"])),
                        "uin": json.dumps(str(page["uin"])),
                    }
                else:
                    body = ("<!DOCTYPE html><meta charset='utf-8'><title>密码登录</title>"
                            "<p>这是密码登录专用窗口，和日常浏览器分开。</p>"
                            "<p>需要滑动时会在这里出现，不要换到平时那个窗口。</p>")
                raw = body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n) if n else b""
                try:
                    data = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    data = {}
                box["ticket"] = str(data.get("ticket") or "")
                box["randstr"] = str(data.get("randstr") or "")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")

        self.httpd = http.server.HTTPServer(("127.0.0.1", 0), _H)
        http_port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        dbg = socket.socket()
        dbg.bind(("127.0.0.1", 0))
        dbg_port = dbg.getsockname()[1]
        dbg.close()
        self.dbg_port = dbg_port
        self.proc = subprocess.Popen(
            [exe, f"--user-data-dir={self.profile}",
             f"--remote-debugging-port={dbg_port}",
             "--remote-allow-origins=*",
             "--no-first-run", "--no-default-browser-check",
             "--disable-sync", "--disable-extensions",
             "--disable-popup-blocking", "--hide-crash-restore-bubble",
             f"--window-size={WINDOW_WIDTH},{WINDOW_HEIGHT}",
             f"--app=http://127.0.0.1:{http_port}/"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        page_url = ""
        deadline = time.time() + WINDOW_START_SEC
        while time.time() < deadline and not page_url:
            try:
                rows = requests.get(
                    f"http://127.0.0.1:{dbg_port}/json/list", timeout=1).json()
            except (requests.RequestException, ValueError):
                time.sleep(DEBUG_POLL_SEC)
                continue
            for row in rows:
                if row.get("type") == "page" and row.get("webSocketDebuggerUrl"):
                    page_url = row["webSocketDebuggerUrl"]
                    break
            if not page_url:
                time.sleep(DEBUG_POLL_SEC)
        if not page_url:
            self.close()
            return "独立登录窗口没有连上"
        self.ws = _Ws(page_url)
        self.cdp = _Cdp(self.ws)
        self.cdp.call("Page.enable")
        self.cdp.call("Network.enable")
        self.cdp.call("Network.setExtraHTTPHeaders", {"headers": {
            "Referer": "https://xui.ptlogin2.qq.com/",
        }})
        try:
            self.cdp.call("Page.bringToFront")
        except (OSError, TimeoutError):
            pass
        return ""

    def close(self) -> None:
        if self.cdp:
            try:
                self.cdp.call("Browser.close", timeout=KILL_WAIT_SEC)
            except (OSError, TimeoutError):
                pass
            self.cdp = None
        if self.ws:
            self.ws.close()
            self.ws = None
        if self.httpd:
            try:
                self.httpd.shutdown()
                self.httpd.server_close()
            except OSError:
                pass
            self.httpd = None
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.wait(timeout=KILL_WAIT_SEC)
            except subprocess.TimeoutExpired:
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=flags)
        self.proc = None
        _kill_profile(self.profile)

    def _eval(self, expr: str, timeout: float = 20, await_promise: bool = False):
        result = self.cdp.call("Runtime.evaluate", {
            "expression": expr, "returnByValue": True, "awaitPromise": await_promise,
        }, timeout=timeout)
        if result.get("exceptionDetails"):
            raise OSError("页面脚本失败")
        return (result.get("result") or {}).get("value")

    def goto(self, url: str, needle: str, timeout: float = PAGE_WAIT_SEC) -> str:
        self._raise_if_closed()
        self.cdp.call("Page.navigate", {"url": url}, timeout=15)
        end = time.time() + timeout
        text = ""
        while time.time() < end:
            self._raise_if_closed()
            time.sleep(DEBUG_POLL_SEC)
            try:
                text = self._eval(
                    "(document.documentElement&&(document.documentElement.innerText"
                    "+'\\n'+document.documentElement.outerHTML))||''", timeout=2) or ""
            except (OSError, TimeoutError):
                self._raise_if_closed()
                continue
            if needle in text:
                return text
        self._raise_if_closed()
        return text

    def open_until(self, url: str, href_part: str, timeout: float = PAGE_WAIT_SEC) -> bool:
        self._raise_if_closed()
        self.cdp.call("Page.navigate", {"url": url}, timeout=15)
        end = time.time() + timeout
        while time.time() < end:
            self._raise_if_closed()
            time.sleep(DEBUG_POLL_SEC)
            try:
                href = self._eval("location.href", timeout=2) or ""
                state = self._eval("document.readyState", timeout=2) or ""
            except (OSError, TimeoutError):
                self._raise_if_closed()
                continue
            if href_part in href and state == "complete":
                return True
        self._raise_if_closed()
        return False

    def follow(self, url: str, timeout: float = PAGE_WAIT_SEC) -> None:
        try:
            before_href = self._eval("location.href") or ""
        except (OSError, TimeoutError):
            before_href = ""
        before_skey = self.cookie("skey")
        self._raise_if_closed()
        self.cdp.call("Page.navigate", {"url": url}, timeout=15)
        end = time.time() + timeout
        while time.time() < end:
            self._raise_if_closed()
            time.sleep(0.3)
            try:
                href = self._eval("location.href", timeout=2) or ""
                state = self._eval("document.readyState", timeout=2) or ""
                skey = self.cookie("skey")
            except (OSError, TimeoutError):
                self._raise_if_closed()
                continue
            if not href or href == before_href or state != "complete":
                continue
            if "check_sig" in href:
                continue
            if skey and (skey != before_skey or "ptlogin2" not in href):
                time.sleep(0.4)
                return

    def cookie(self, name: str) -> str:
        vals = [c.get("value") or "" for c in self.dump_cookies()
                if c.get("name") == name and c.get("value")]
        return vals[-1] if vals else ""

    def dump_cookies(self):
        return self.cdp.call("Network.getAllCookies").get("cookies") or []

    def set_cookie(self, name: str, value: str, domain: str, path: str = "/",
                   expires=None) -> None:
        params = {"name": name, "value": value, "domain": domain, "path": path or "/",
                  "secure": str(domain).endswith("qq.com")}
        if expires:
            params["expires"] = expires
        self.cdp.call("Network.setCookie", params)

    def inject(self, session) -> None:
        for c in session.session.cookies:
            if c.name not in DEVICE_COOKIES or not c.domain:
                continue
            try:
                self.set_cookie(c.name, c.value, c.domain, c.path or "/", c.expires)
            except (OSError, TimeoutError):
                log.debug("独立窗口没种上 cookie %s", c.name)

    def show_slider(self, aid: str, sid: str, uin: str, timeout: int = SLIDER_WAIT_SEC):
        self.page.update(aid=str(aid), sid=str(sid), uin=str(uin))
        self.box.clear()
        try:
            self.cdp.call("Page.bringToFront")
        except (OSError, TimeoutError):
            pass
        doc = ("<!DOCTYPE html><meta charset='utf-8'><p>请在这个窗口里完成滑动，"
               "不要换到平时的浏览器。</p>"
               "<script src='https://ssl.captcha.qq.com/TCaptcha.js'></script>")
        try:
            self._eval("document.open();document.write(%s);document.close();'ok'"
                       % json.dumps(doc))
            end = time.time() + 8
            ready = False
            while time.time() < end:
                self._raise_if_closed()
                ready = bool(self._eval("!!window.TencentCaptcha", timeout=2))
                if ready:
                    break
                time.sleep(DEBUG_POLL_SEC)
            if ready:
                expr = (
                    "window.__cap='';"
                    "var cap=new TencentCaptcha(%s,function(res){window.__cap=JSON.stringify(res||{});},"
                    "{sid:%s,uin:%s,type:'popup',enableAged:true});cap.show();'ok'"
                ) % (json.dumps(str(aid)), json.dumps(str(sid)), json.dumps(str(uin)))
                self._eval(expr)
                raw = ""
                end = time.time() + timeout
                while time.time() < end and not raw:
                    self._raise_if_closed()
                    raw = self._eval("window.__cap", timeout=2) or ""
                    if not raw:
                        time.sleep(DEBUG_POLL_SEC)
                try:
                    res = json.loads(raw) if raw else {}
                except (TypeError, json.JSONDecodeError):
                    res = {}
                ticket = str(res.get("ticket") or "")
                randstr = str(res.get("randstr") or res.get("randStr") or "")
                if res.get("ret") == 0 and ticket and randstr:
                    return ticket, randstr
                if res.get("ret") == 2:
                    return None
        except (OSError, TimeoutError) as exc:
            if self.gone() or WINDOW_CLOSED in str(exc):
                raise OSError(WINDOW_CLOSED) from exc
            log.debug("登录页里打开滑块失败，改走独立页: %s", exc)
        self._raise_if_closed()
        self.box.clear()
        port = self.httpd.server_address[1]
        self.cdp.call("Page.navigate", {"url": f"http://127.0.0.1:{port}/slide"}, timeout=15)
        end = time.time() + timeout
        while time.time() < end and not self.box.get("ticket"):
            self._raise_if_closed()
            time.sleep(0.2)
        if self.box.get("ticket") and self.box.get("randstr"):
            return self.box["ticket"], self.box["randstr"]
        return None


def _take_cookies(session, items) -> None:
    for c in items or []:
        name = c.get("name") or ""
        value = c.get("value")
        domain = c.get("domain") or ""
        path = c.get("path") or "/"
        if not name or value is None or not domain:
            continue
        try:
            session.session.cookies.clear(domain, path, name)
        except KeyError:
            pass
        exp = c.get("expires")
        kw = {}
        if isinstance(exp, (int, float)) and exp > 0:
            kw["expires"] = exp
        session.session.cookies.set(name, value, domain=domain, path=path, **kw)


def _fail(msg, code=""):
    return {"ok": False, "captcha": False, "code": code, "msg": msg}


def login_in_window(session, uin: str, password: str, low_login: bool = True,
                    on_status=None, stop=None) -> dict:
    """在独立窗口里完成 check、滑块和密码提交。"""
    win = LoginWindow(session.pt_appid)
    try:
        if on_status:
            on_status("正在打开独立登录窗口…")
        err = win.start()
        if err:
            return _fail(err)
        if stop and stop():
            return _fail(WINDOW_CLOSED)
        win.inject(session)
        guid_before = win.cookie("pt_guid_sig") or session._cookie("pt_guid_sig") or ""
        xlogin = "https://xui.ptlogin2.qq.com/cgi-bin/xlogin?" + urllib.parse.urlencode(
            session._xlogin_params("1" if low_login else "0"))
        if not win.open_until(xlogin, "ptlogin2.qq.com", PAGE_WAIT_SEC):
            msg = WINDOW_CLOSED if win.gone() else "独立窗口没打开登录页"
            return _fail(msg)
        if guid_before and win.cookie("pt_guid_sig") != guid_before:
            win.set_cookie("pt_guid_sig", guid_before, PTLOGIN_DOMAIN)
        login_sig = win.cookie("pt_login_sig") or ""
        check = "https://ssl.ptlogin2.qq.com/check?" + urllib.parse.urlencode({
            "regmaster": "", "pt_tea": "2", "pt_vcode": "1", "uin": uin,
            "appid": session.pt_appid, "js_ver": "26071711", "js_type": "1",
            "login_sig": login_sig, "u1": session.game_url, "r": str(random.random()),
            "pt_uistyle": "22", "daid": session.daid, "pt_3rd_aid": "0",
        })
        text = win.goto(check, "ptui_checkVC", PAGE_WAIT_SEC)
        quoted = re.findall(r"'((?:\\.|[^'\\])*)'", text or "")
        if len(quoted) < 7:
            head = (text or "")[:120].replace("\n", " ")
            return _fail(f"独立窗口里的 check 无法解析：{head}")
        check_ret, vcode, salt_js, verifysession, randsalt, ptdrvs, sid = quoted[:7]
        if check_ret == "2":
            return _fail("QQ 号不对", "2")
        if check_ret not in ("0", "1", "3"):
            return _fail(f"check 被拒（code={check_ret}）", check_ret)
        salt = _js_string_bytes(salt_js)
        if len(salt) < 8:
            salt = salt.ljust(8, b"\x00")
        ticket, randstr = "", ""
        if check_ret == "1":
            if on_status:
                on_status("请在独立窗口里完成滑动")
            log.info("密码登录要滑块 uin=%s", uin)
            got = win.show_slider(session.pt_appid, sid or "", uin)
            if not got:
                msg = WINDOW_CLOSED if win.gone() else "滑动没有完成"
                return _fail(msg, "1")
            ticket, randstr = got
        pending = {
            "uin": uin, "salt_hex": salt.hex(), "vcode": vcode or "!AAA",
            "verifysession": verifysession or "", "randsalt": randsalt or "2",
            "ptdrvs": ptdrvs or "", "sid": sid or "", "login_sig": login_sig,
        }
        return _submit(session, password, pending, low_login, ticket, randstr, win, on_status, stop)
    except (OSError, TimeoutError) as exc:
        log.info("独立窗口登录中断: %s", exc)
        msg = WINDOW_CLOSED if WINDOW_CLOSED in str(exc) or win.gone() else f"独立窗口登录中断: {exc}"
        return _fail(msg)
    finally:
        win.close()


def _submit(session, password, pending, low_login, ticket, randstr, win, on_status, stop):
    uin = pending.get("uin") or ""
    salt = bytes.fromhex(pending.get("salt_hex") or "")
    if len(salt) < 8:
        salt = salt.ljust(8, b"\x00")
    if ticket and randstr:
        vcode, verify, pt_vcode = randstr, ticket, "1"
    else:
        vcode = pending.get("vcode") or "!AAA"
        verify = pending.get("verifysession") or ""
        pt_vcode = "0"
    try:
        enc = encrypt_pt_password(password, salt, vcode)
    except (ValueError, TypeError) as exc:
        return _fail(f"密码加密失败: {exc}")
    params = {
        "u": uin, "verifycode": vcode, "pt_vcode_v1": pt_vcode,
        "pt_verifysession_v1": verify, "p": enc,
        "pt_randsalt": pending.get("randsalt") or "2",
        "u1": session.game_url, "ptredirect": "0", "h": "1", "t": "1", "g": "1",
        "from_ui": "1", "ptlang": "2052",
        "action": f"2-0-{int(time.time() * 1000)}",
        "js_ver": "26071711", "js_type": "1",
        "login_sig": pending.get("login_sig") or "",
        "pt_uistyle": "22",
        "aid": session.pt_appid, "daid": session.daid,
    }
    if pending.get("ptdrvs"):
        params["ptdrvs"] = pending["ptdrvs"]
    if pending.get("sid"):
        params["sid"] = pending["sid"]
    if ticket:
        params["ticket"] = ticket
        params["rand_str"] = randstr
    if low_login:
        params["low_login_enable"] = "1"
        params["low_login_hour"] = "720"
    try:
        text = win.goto(
            "https://ssl.ptlogin2.qq.com/login?" + urllib.parse.urlencode(params),
            "ptuiCB", PAGE_WAIT_SEC)
    except (OSError, TimeoutError) as exc:
        return _fail(f"login 失败: {exc}")
    m = re.search(r"ptuiCB\('(\d+)','\d+','([^']*)','\d+','([^']*)'", text or "")
    if not m:
        head = (text or "")[:120].replace("\n", " ")
        return _fail(f"login 响应无法解析：{head}")
    code, url, msg = m.group(1), m.group(2), m.group(3)
    if code == "10009":
        try:
            _take_cookies(session, win.dump_cookies())
        except (OSError, TimeoutError):
            pass
        pending["sms"] = True
        pending["password"] = password
        pending["ticket"] = ticket
        pending["randstr"] = randstr
        pending["low_login"] = low_login
        pending["at"] = time.time()
        session._pwd_pending = pending
        session._save_cookies()
        phone = session._cookie("pt_sms_phone") or msg or ""
        log.info("密码登录要短信验证 uin=%s", uin)
        if on_status:
            on_status("请发送短信验证码" + (f"，手机 {phone}" if phone else ""))
        return {
            "ok": False, "captcha": False, "sms": True, "code": code,
            "phone": phone,
            "msg": "请发送短信验证码" + (f"，手机 {phone}" if phone else ""),
        }
    if code != "0":
        log.info("密码登录被拒 uin=%s code=%s %s", uin, code, (msg or "")[:60])
        text = msg or f"登录失败 code={code}"
        if any(k in text for k in ("安全风险", "常用设备", "更换网络")):
            text += "。密码是从这台机器提交的，机房 IP 常被腾讯判成异常环境。扫码登录不受这条限制。"
        return _fail(text, code)
    try:
        win.follow(url, PAGE_WAIT_SEC)
        _take_cookies(session, win.dump_cookies())
    except (OSError, TimeoutError) as exc:
        return _fail(f"check_sig 失败: {exc}", "0")
    session._save_cookies()
    if session.is_valid():
        log.info("密码登录完成，uin=%s", session.uin)
        return {"ok": True, "captcha": False, "code": "0", "msg": msg or "登录成功"}
    log.error("密码登录 check_sig 后游戏页仍不认 uin=%s", uin)
    return _fail("check_sig 后游戏页仍不认这张票", "0")
