# tankstorm-keepalive  Copyright (C) 2026 Dimlitter
# SPDX-License-Identifier: AGPL-3.0-or-later
"""全图找人：用玩家自己的攻打号打开城市第 1 页，按 UID 找人。

开面板仍走现有 RceCountryOpt type:3，pageInx=0。一次发出 5 座城，等回包再分析。
每个国家的首都，以及和首都相邻的城，都不扫。
"""

import time

from . import citydb, country_war
from .daily import (
    _beat, _drain_incoming, _read_path, _sock_local, _stop_set,
    bind_beat, raise_if_stopped, read_my_country)
from .log import get_logger

log = get_logger()

CITY_BURST = 5         # 一次发出的城市数，回包到齐再看下一批
WAIT_CITY = 8.0        # 一批城市回包超时
WAIT_EXTRA = 0.8       # 每多一座城多等的秒数
QUIET_SEC = 0.8        # 回包到齐后再多收一会儿，把名单捞齐
SOCK_WAIT = 0.4        # 等回包时每次 recv 的超时
UID_MAX = 32           # UID 最长位数
PAGE_SHOW = 1          # 页面上的第 1 页。协议页码从 0 起


def scan_cities() -> list:
    """全图要扫的城。跳过每个国家的首都，以及官方相邻表里和首都连着的城。"""
    citydb.ensure_catalog()
    rows = citydb.list_cities()
    capitals = [int(cid) for cid, _name, _home, _cn in rows
                if country_war._is_capital(cid)]
    skip = set(capitals)
    for cap in capitals:
        skip.update(citydb.neighbors(cap))
    return [int(cid) for cid, _name, _home, _cn in rows if int(cid) not in skip]


def find_uid(rec, sock, config, uid, on_progress=None, beat=None):
    """扫全图第 1 页找这个 UID。找到返回 (True, 说明)，否则 (False, 原因)。"""
    uid = str(uid or "").strip()
    if not uid.isdigit() or len(uid) > UID_MAX:
        return False, "UID 要是数字"
    conf = (config.get("国战", {}) or {}) if isinstance(config, dict) else {}
    country = int(conf.get("自己国家ID") or 0) or read_my_country(rec)
    if not country:
        return False, "读不到自己的国家ID，停手"
    restore = bind_beat(beat)
    try:
        return _find(rec, sock, country, uid, on_progress)
    finally:
        restore()


def _find(rec, sock, country, uid, on_progress):
    power, loc, _, panel = country_war._panel(sock, rec, country)
    if panel is None:
        return False, "读不到国战面板，停手"
    cities = scan_cities()
    if not cities:
        return False, "城市目录是空的，扫不了"
    log.info("[全图找人] 自己国家=%s 当前城市=%s 行动力=%s；UID %s，共 %d 座城，一次 %d 座",
             country, loc, power, uid, len(cities), CITY_BURST)
    done = 0
    for i in range(0, len(cities), CITY_BURST):
        raise_if_stopped()
        batch = cities[i:i + CITY_BURST]
        names = "、".join(
            f"{cid} {citydb.city_name(cid) or ''}".strip() for cid in batch)
        _note(on_progress, f"已扫 {done}/{len(cities)} 座，正在扫 {names}")
        got = _burst_open_cities(sock, rec, country, batch)
        for cid in batch:
            row = got.get(cid) or {}
            hit = country_war._listed_user(row.get("players") or [], uid)
            if hit:
                text = _found_text(uid, cid, hit, row)
                _note(on_progress, text)
                log.info("[全图找人] %s", text.replace("\n", " "))
                return True, text
            if row.get("retry"):
                hit, row = _retry_city(sock, rec, country, cid, uid)
                if hit:
                    text = _found_text(uid, cid, hit, row)
                    _note(on_progress, text)
                    log.info("[全图找人] %s", text.replace("\n", " "))
                    return True, text
        done += len(batch)
    text = f"扫完 {len(cities)} 座城的第 {PAGE_SHOW} 页，没有 UID {uid}"
    log.info("[全图找人] %s", text)
    return False, text


def _burst_open_cities(sock, rec, country, cities):
    """一次把这几座城的第 1 页打开，再按城把慢慢回来的名单对上。

    请求仍是 type:3、pageInx=0，和 list_city_players 开面板同一条。
    回包按 cityData.field3 / nCityID 对城。对不上或没回包的城标 retry。
    """
    cities = [int(c) for c in cities]
    out = {cid: {"cd": None, "players": [], "retry": True} for cid in cities}
    if not cities or rec is None:
        return out
    country = int(country or 0)
    log.info("[全图找人] 一次发出 %d 座城：%s",
             len(cities), "、".join(str(c) for c in cities))
    first = rec.seq_mark()
    for cid in cities:
        country_war._send(sock, rec, 3, country=country, city=cid, page=0)
    unmatched = list(cities)
    opts = {}
    seen = set()

    def _take():
        for seq, data in country_war._hist_since(rec, country_war.RSE, first):
            if seq in seen or not isinstance(data, dict):
                continue
            if data.get("type") != 3:
                continue
            got = _read_path(data, "cityData.field3")
            if isinstance(got, int) and not isinstance(got, bool) and got in unmatched:
                cid = got
            elif unmatched:
                cid = unmatched[0]
            else:
                seen.add(seq)
                continue
            unmatched.remove(cid)
            opts[cid] = (seq, data)
            seen.add(seq)

    def _users_ready():
        if unmatched or not opts:
            return False
        seqs = {}
        for seq, data in country_war._hist_since(rec, country_war.USER_LST, first):
            if not isinstance(data, dict):
                continue
            cid = data.get("nCityID")
            if cid in opts:
                seqs.setdefault(cid, []).append(seq)
        for cid, (_seq, data) in opts.items():
            cnt = _user_cnt(data)
            if cnt is not None and cnt <= 0:
                continue
            if not seqs.get(cid):
                return False
        return True

    deadline = time.time() + WAIT_CITY + WAIT_EXTRA * max(0, len(cities) - 1)
    quiet_at = None
    last_mark = None
    while time.time() < deadline:
        raise_if_stopped()
        if _stop_set():
            raise OSError("连接中断")
        _take()
        mark = (len(opts), sum(
            1 for _seq, data in country_war._hist_since(
                rec, country_war.USER_LST, first)
            if isinstance(data, dict)))
        if _users_ready() and mark == last_mark:
            if quiet_at is None:
                quiet_at = time.time()
            elif time.time() - quiet_at >= QUIET_SEC:
                break
        else:
            quiet_at = None
            last_mark = mark
        _beat()
        try:
            sock.settimeout(SOCK_WAIT)
            data = sock.recv(8192)
            if not data:
                break
        except TimeoutError:
            continue
        except OSError:
            break
        fn = getattr(_sock_local, "on_recv", None)
        if fn is not None:
            fn(data)
        _drain_incoming()
    _take()

    buckets = {cid: [] for cid in cities}
    order = sorted(((seq, cid) for cid, (seq, _data) in opts.items()),
                   key=lambda item: item[0])
    for seq, data in country_war._hist_since(rec, country_war.USER_LST, first):
        if not isinstance(data, dict):
            continue
        cid = data.get("nCityID")
        if cid not in buckets:
            if not order:
                continue
            cid = order[0][1]
            for oseq, ocity in order:
                if oseq < seq:
                    cid = ocity
                else:
                    break
        if cid in buckets:
            buckets[cid].extend(country_war._users_in(data))

    for cid in cities:
        got = opts.get(cid)
        players, seen_uid = [], set()
        for player in buckets.get(cid) or []:
            key = player.get("uid") or id(player)
            if key in seen_uid:
                continue
            seen_uid.add(key)
            players.append(player)
        cd = got[1] if got else None
        retry = cd is None
        if isinstance(cd, dict):
            ret = cd.get("ret")
            owner = _read_path(cd, "cityData.field2")
            got_city = _read_path(cd, "cityData.field3")
            if ret not in (0, None):
                retry = True
            elif got_city not in (None, cid):
                retry = True
            elif (not players and isinstance(owner, int) and owner
                  and owner != country and (_user_cnt(cd) or 0) != 0):
                retry = True
            else:
                retry = False
        out[cid] = {"cd": cd, "players": players, "retry": retry,
                    "owner": _read_path(cd, "cityData.field2") if cd else None,
                    "userCnt": _user_cnt(cd) if cd else None}
    return out


def _retry_city(sock, rec, country, city_id, uid):
    """这一座城这批发对不上。按现有开面板逻辑用归属国再开一次第 1 页。"""
    listed = country_war.list_city_players(
        rec, sock, {"国战": {"自己国家ID": country}}, city_id,
        country=country, start_page=0, end_page=0, burst=1)
    players = listed.get("玩家") or []
    hit = country_war._listed_user(players, uid)
    row = {"players": players, "owner": listed.get("owner"),
           "userCnt": listed.get("userCnt"), "retry": False}
    return hit, row


def _user_cnt(cd):
    if not isinstance(cd, dict):
        return None
    cnt = cd.get("userCnt")
    if not isinstance(cnt, int) or isinstance(cnt, bool):
        cnt = _read_path(cd, "cityData.field5")
    if isinstance(cnt, int) and not isinstance(cnt, bool):
        return cnt
    return None


def _found_text(uid, city_id, player, row):
    name = citydb.city_name(city_id) or ""
    where = f"{city_id} {name}".strip()
    who = player.get("name") or ""
    lines = [
        f"找到 UID {uid}" + (f" {who}" if who else ""),
        f"城市 {where}",
        f"第 {PAGE_SHOW} 页",
    ]
    bits = []
    for key, label in (
            ("lvl", "等级"), ("morale", "士气"), ("combatPowerValue", "战力"),
            ("countryID", "国家"), ("vipLevel", "VIP"),
            ("officerPosition", "官职"), ("leagueTitle", "军团")):
        val = player.get(key)
        if val in (None, ""):
            continue
        bits.append(f"{label} {val}")
    if bits:
        lines.append("页内 " + "，".join(bits))
    cnt = row.get("userCnt") if isinstance(row, dict) else None
    if isinstance(cnt, int) and not isinstance(cnt, bool):
        lines.append(f"城里 {cnt} 人")
    owner = row.get("owner") if isinstance(row, dict) else None
    if isinstance(owner, int) and not isinstance(owner, bool) and owner:
        oname = citydb.country_name(owner) or ""
        lines.append(f"归属 {owner}" + (f" {oname}" if oname else ""))
    return "\n".join(lines)


def _note(on_progress, text):
    if on_progress:
        on_progress(text)
