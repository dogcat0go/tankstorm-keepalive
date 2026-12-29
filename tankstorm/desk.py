# tankstorm-keepalive  Copyright (C) 2026 Dimlitter
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# 本程序是自由软件：你可以依据自由软件基金会发布的 GNU Affero 通用公共许可证
# （第 3 版，或你选择的任何更新版本）之条款，再分发和/或修改它。
# 本程序希望能有用，但不提供任何担保；甚至不含适销性或特定用途适用性的默示担保。
# 详见随附的 LICENSE 文件，或 <https://www.gnu.org/licenses/>。
"""管理页的指挥测试：同一组区服、同国组队，在地图上点城。

城市表没有坐标。位置按已经存下的 CityData 连接来排：
马奇诺在中心，六座内圈城围着它，再往外是一圈中立城，六个国家贴在外圈。
整张图左右对调，巴黎在左边。
编队名称默认是国战编队。填写对方账号发出邀请，对方接受后才入队。
编队任务有开始、暂停和结束。结束之后队员还在，下次可以再开始。
任务进行或暂停时，已加入的号自己的攻打和日常先停。
指挥者可以暂停或启动单个队员正在进行的任务。暂停后这个号尽快停手，启动后继续原来的任务。暂停期间指挥者仍能给这个队员下其他指令。
"""

import math
import threading
import time
from datetime import datetime, timezone

from . import citydb

_fight_io = threading.local()

_OPS = {
    "move": "移动",
    "morale": "补士气",
    "open": "打开城市",
    "attack": "攻打",
    "clear": "清城",
}
_ATTACK_STEPS = 8
_TEAM_NAME = "国战编队"
_STRATEGY_MORALE = 500
_STRATEGY_HOPS_MIN = 1
_STRATEGY_HOPS_MAX = 2
_CARD_CAP_MAX = 999
_IDLE_END_MINUTES = 10
_IDLE_END_SEC = _IDLE_END_MINUTES * 60
_SQUAD_BUSY = "当前国战组队，正在进行"
# 同一组里的区服可以互相邀请。组外的区号只和自己相同的区号一组。
_REGION_GROUPS = (
    (1, 1),
    (2, 3),
    (4, 18),
    (19, 27),
    (28, 32),
    (33, 33),
    (34, 36),
)


def layout_cities(graph: dict):
    """把城市图画成坐标。返回 (城市列表, 宽, 高)。

    目录里有马奇诺和 9301–9318 这一圈时，按这条已经存下的连接来排。
    缺了这一圈就按原属国分成几块。
    """
    if not graph:
        return [], 320, 180
    if _war_cycle(graph):
        return _layout_war_map(graph)
    return _layout_blocks(graph)


def _war_cycle(graph) -> list:
    """沿连接把 9301–9318 走成一圈。走不成返回空。"""
    ring = {i for i in range(9301, 9319) if i in graph}
    if len(ring) < 18 or 9101 not in graph:
        return []
    mates = {}
    for cid in ring:
        near = [int(n) for n in (graph[cid].get("near") or ()) if int(n) in ring]
        if len(near) != 2:
            return []
        mates[cid] = near
    start = 9301 if 9301 in mates else min(mates)
    forward = start + 1 if start + 1 in mates[start] else min(mates[start])
    order = [start]
    prev, cur = start, forward
    while cur != start and len(order) <= 18:
        order.append(cur)
        a, b = mates[cur]
        prev, cur = cur, a if b == prev else b
    if len(order) != 18 or cur != start:
        return []
    return order


# 内圈六座城各对着外圈连续的三座。对应关系是 CityData 的连接，不是另外画的。
_FORT_OUTERS = {
    9201: (9302, 9303, 9304),
    9202: (9317, 9318, 9301),
    9203: (9314, 9315, 9316),
    9204: (9311, 9312, 9313),
    9205: (9308, 9309, 9310),
    9206: (9305, 9306, 9307),
}
_CX = _CY = 700.0
_MAP = 1400


def _at(deg, radius):
    """角度从正上方起、顺时针增大，再左右对调，巴黎落在左边。"""
    rad = math.radians(deg)
    return _CX - radius * math.sin(rad), _CY - radius * math.cos(rad)


def _layout_deg(x, y):
    """屏幕坐标还原成排版角度。_at 做过左右对调，这里把对调算回去。"""
    return math.degrees(math.atan2(_CX - x, _CY - y)) % 360


def _mean_deg(degs):
    if not degs:
        return 0.0
    s = sum(math.sin(math.radians(d)) for d in degs)
    c = sum(math.cos(math.radians(d)) for d in degs)
    if s == 0 and c == 0:
        return float(degs[0])
    return math.degrees(math.atan2(s, c)) % 360


def _layout_war_map(graph):
    order = _war_cycle(graph)
    ang = {cid: i * (360 / len(order)) for i, cid in enumerate(order)}
    pos = {9101: (_CX, _CY)}
    for cid, deg in ang.items():
        pos[cid] = _at(deg, 310)
    fort_ang = {}
    for fort, outers in _FORT_OUTERS.items():
        degs = [ang[c] for c in outers if c in ang]
        if fort in graph and degs:
            fort_ang[fort] = _mean_deg(degs)
            pos[fort] = _at(fort_ang[fort], 118)
    for cid in range(9319, 9331):
        if cid not in graph:
            continue
        degs = [ang[int(n)] for n in (graph[cid].get("near") or ()) if int(n) in ang]
        if not degs:
            degs = [fort_ang[int(n)] for n in (graph[cid].get("near") or ()) if int(n) in fort_ang]
        if degs:
            pos[cid] = _at(_mean_deg(degs), 210)
    for cid in range(7301, 7305):
        if cid not in graph:
            continue
        degs = []
        for n in graph[cid].get("near") or ():
            n = int(n)
            if n in ang:
                degs.append(ang[n])
            elif n in fort_ang:
                degs.append(fort_ang[n])
            elif n in pos and n != cid:
                degs.append(_layout_deg(*pos[n]))
        if degs:
            pos[cid] = _at(_mean_deg(degs), 168)
    for country in range(1, 7):
        smalls = []
        for seq in (301, 302, 303):
            cid = country * 1000 + seq
            if cid not in graph:
                continue
            outers = [int(n) for n in (graph[cid].get("near") or ()) if int(n) in ang]
            if not outers:
                continue
            deg = ang[outers[0]]
            pos[cid] = _at(deg, 400)
            big = cid - 100
            if big in graph:
                pos[big] = _at(deg, 485)
            smalls.append(deg)
        cap = country * 1000 + 101
        if cap in graph and smalls:
            pos[cap] = _at(_mean_deg(smalls), 575)
        for seq in (201, 203):
            big = country * 1000 + seq
            modo = country * 10000 + seq * 10
            if modo in graph and big in pos:
                # 顺着相连大城往外放，停在城圈外侧。
                pos[modo] = _at(_layout_deg(*pos[big]), 550)
    pending = [cid for cid in graph if cid not in pos]
    for _ in range(4):
        still = []
        for cid in pending:
            nbrs = [pos[int(n)] for n in (graph[cid].get("near") or ()) if int(n) in pos]
            if not nbrs:
                still.append(cid)
                continue
            pos[cid] = (sum(p[0] for p in nbrs) / len(nbrs), sum(p[1] for p in nbrs) / len(nbrs))
        pending = still
        if not pending:
            break
    for i, cid in enumerate(sorted(pending)):
        pos[cid] = (40 + (i % 8) * 28, 24 + (i // 8) * 22)
    placed = [_city_point(graph, cid, xy[0], xy[1]) for cid, xy in sorted(pos.items()) if cid in graph]
    return placed, _MAP, _MAP


def _city_point(graph, cid, x, y):
    info = graph[cid]
    home = int(info.get("home") or 0)
    dx, dy = x - _CX, y - _CY
    dist = math.hypot(dx, dy) or 1
    lx, ly = (x, y + 16) if dist < 2 else (x + dx / dist * 14, y + dy / dist * 14)
    return {
        "id": int(cid),
        "name": info.get("name") or "",
        "x": round(x, 1),
        "y": round(y, 1),
        "lx": round(lx, 1),
        "ly": round(ly, 1),
        "home": home,
        "owner": int(info.get("owner") or 0),
        "users": int(info.get("users") or 0),
        "capital": int(cid) == home * 1000 + 101 and home in range(1, 7),
        "near": sorted(int(n) for n in (info.get("near") or ())),
    }


def _layout_blocks(graph):
    homes = {}
    for cid, info in graph.items():
        homes.setdefault(int(info.get("home") or 0), []).append(int(cid))
    blocks = []
    for home, ids in sorted(homes.items()):
        depth = _home_depth(graph, home, ids)
        groups = {}
        for cid in ids:
            groups.setdefault(depth[cid], []).append(cid)
        span = 20 + max(groups) * 26
        blocks.append((home, groups, span))
    x, y = 28, 28
    row_h = 0
    max_x, max_y = 320, 180
    placed = []
    for home, groups, span in blocks:
        if x > 28 and x + span * 2 > 1040:
            x = 28
            y += row_h + 32
            row_h = 0
        cx, cy = x + span, y + span
        for ring, members in groups.items():
            members.sort()
            radius = 0 if ring == 0 else 18 + ring * 24
            for i, cid in enumerate(members):
                if radius == 0:
                    px, py = cx, cy
                else:
                    ang = (i / len(members)) * math.tau + ring * 0.35
                    px = cx + radius * math.cos(ang)
                    py = cy + radius * math.sin(ang)
                info = graph[cid]
                near = info.get("near") or ()
                placed.append({
                    "id": cid,
                    "name": info.get("name") or "",
                    "x": round(px, 1),
                    "y": round(py, 1),
                    "home": int(info.get("home") or 0),
                    "owner": int(info.get("owner") or 0),
                    "users": int(info.get("users") or 0),
                    "capital": cid == home * 1000 + 101,
                    "near": sorted(int(n) for n in near),
                })
        x += span * 2 + 40
        row_h = max(row_h, span * 2)
        max_x = max(max_x, x)
        max_y = max(max_y, y + span * 2 + 20)
    return placed, int(max_x + 8), int(max_y + 8)


def _home_depth(graph, home, ids) -> dict:
    own = set(ids)
    cap = home * 1000 + 101
    root = cap if cap in own else min(own)
    depth = {root: 0}
    queue = [root]
    while queue:
        cur = queue.pop(0)
        for nxt in graph[cur].get("near") or ():
            if nxt in own and nxt not in depth:
                depth[nxt] = depth[cur] + 1
                queue.append(nxt)
    extra = (max(depth.values()) if depth else 0) + 1
    for cid in ids:
        depth.setdefault(cid, extra)
    return depth


def snapshot() -> dict:
    graph = citydb.city_map()
    cities, width, height = layout_cities(graph)
    accounts = _accounts()
    return {
        "cities": cities,
        "width": width,
        "height": height,
        "accounts": accounts,
        "teams": _teams(),
        "countries": _countries(),
    }


def _clean_name(raw) -> tuple:
    text = " ".join(str(raw or "").split())
    if not text:
        return _TEAM_NAME, ""
    if len(text) > 16:
        return "", "编队名称最多 16 个字"
    return text, ""


def region_group(region) -> tuple:
    """区服所在的组。返回 (起始区, 结束区)；没有区号返回空。"""
    try:
        face = int(region or 0)
    except (TypeError, ValueError):
        return ()
    if face <= 0:
        return ()
    for start, end in _REGION_GROUPS:
        if start <= face <= end:
            return (start, end)
    return (face, face)


def same_region_group(left, right) -> bool:
    """两个区服是否在同一组。"""
    a, b = region_group(left), region_group(right)
    return bool(a) and a == b


def create_team(organizer_id, country_id, name=_TEAM_NAME) -> str:
    """编一支队伍。名称空着就是国战编队。组织者自己也在队里。成功返回空字符串。"""
    try:
        organizer_id = int(organizer_id)
        country_id = int(country_id)
    except (TypeError, ValueError):
        return "账号或国家不对"
    title, why = _clean_name(name)
    if why:
        return why
    who = _account_row(organizer_id)
    if not who:
        return "没有这个账号"
    if not who["qq"]:
        return "这个号还没绑定攻打 QQ"
    if who["region"] <= 0:
        return "这个号还没有区号，进过游戏才会记上"
    if country_id <= 0 or not citydb.country_name(country_id):
        return "要选一个国家"
    if who["country"] and who["country"] != country_id:
        return f"指挥者的国家是{citydb.country_name(who['country']) or who['country']}"
    conn = citydb.connect()
    try:
        other = conn.execute(
            "SELECT team_id FROM war_member WHERE user_id=? AND IFNULL(status,'wait')!='out'",
            (organizer_id,)).fetchone()
        if other:
            return "这个号已经在一支编队里"
        cur = conn.execute(
            "INSERT INTO war_team(region, country_id, organizer_id, name, created_at) "
            "VALUES (?,?,?,?,?)",
            (who["region"], country_id, organizer_id, title, citydb.now_ts()))
        team_id = int(cur.lastrowid)
        conn.execute(
            "INSERT INTO war_member(team_id, user_id, accept, status) VALUES (?,?,1,'in')",
            (team_id, organizer_id))
        conn.commit()
    finally:
        conn.close()
    return ""


def rename_team(team_id, name) -> str:
    """改编队名称。空的改回国战编队。成功返回空字符串。"""
    title, why = _clean_name(name)
    if why:
        return why
    try:
        team_id = int(team_id)
    except (TypeError, ValueError):
        return "没有这支编队"
    conn = citydb.connect()
    try:
        row = conn.execute(
            "SELECT id FROM war_team WHERE id=?", (team_id,)).fetchone()
        if not row:
            return "没有这支编队"
        conn.execute("UPDATE war_team SET name=? WHERE id=?", (title, team_id))
        conn.commit()
    finally:
        conn.close()
    touch_team_op(team_id)
    return ""


def drop_team(team_id) -> str:
    try:
        team_id = int(team_id)
    except (TypeError, ValueError):
        return "没有这支编队"
    members = _member_rows(team_id)
    conn = citydb.connect()
    try:
        row = conn.execute(
            "SELECT id FROM war_team WHERE id=?", (team_id,)).fetchone()
        if not row:
            return "没有这支编队"
        conn.execute("DELETE FROM war_member WHERE team_id=?", (team_id,))
        conn.execute("DELETE FROM war_team WHERE id=?", (team_id,))
        conn.commit()
    finally:
        conn.close()
    for who in members:
        citydb.clear_desk(who["id"])
        citydb.clear_member_pause(who["id"])
    citydb.clear_team_hits(team_id)
    from . import desk_qr
    desk_qr.forget_team(team_id)
    return ""


def invite(team_id, username) -> str:
    """按登录账号邀请。成功返回空字符串。"""
    username = str(username or "").strip()
    if not username:
        return "要填对方的账号"
    try:
        team_id = int(team_id)
    except (TypeError, ValueError):
        return "没有这支编队"
    conn = citydb.connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT id FROM app_user WHERE username=?", (username,)).fetchone()
    finally:
        conn.close()
    if not row:
        return "没有这个账号"
    why = _invite_id(team_id, int(row[0]))
    if not why:
        touch_team_op(team_id)
    return why


def kick(team_id, user_id) -> str:
    """把这个号请出编队。成功返回空字符串。"""
    try:
        team_id = int(team_id)
        user_id = int(user_id)
    except (TypeError, ValueError):
        return "编队或账号不对"
    conn = citydb.connect()
    try:
        team = conn.execute(
            "SELECT organizer_id, IFNULL(name,'') FROM war_team WHERE id=?",
            (team_id,)).fetchone()
        if not team:
            return "没有这支编队"
        if int(team[0]) == user_id:
            return "指挥者不能踢出自己。要散伙就解散这支编队"
        row = conn.execute(
            "SELECT IFNULL(m.status,'wait'), IFNULL(t.task,'idle') "
            "FROM war_member m JOIN war_team t ON t.id=m.team_id "
            "WHERE m.team_id=? AND m.user_id=?",
            (team_id, user_id)).fetchone()
        if not row:
            return "这个号不在这支编队里"
        if row[0] == "out":
            return "已经退出了"
        was_held = row[0] == "in" and row[1] in ("run", "pause")
        conn.execute(
            "UPDATE war_member SET accept=0, status='out' WHERE team_id=? AND user_id=?",
            (team_id, user_id))
        conn.commit()
        title = team[1] or _TEAM_NAME
    finally:
        conn.close()
    if was_held:
        citydb.mark_attack_resume(user_id)
    citydb.clear_desk(user_id)
    citydb.clear_member_pause(user_id)
    citydb.clear_team_hits(team_id)
    citydb.note_desk_text(f"已被请出编队「{title}」", user_id)
    touch_team_op(team_id)
    return ""


def _invite_id(team_id, user_id) -> str:
    who = _account_row(user_id)
    if not who:
        return "没有这个账号"
    if not who["qq"]:
        return "这个号还没绑定攻打 QQ"
    conn = citydb.connect()
    try:
        team = conn.execute(
            "SELECT region, country_id, organizer_id, IFNULL(name,'') FROM war_team WHERE id=?",
            (int(team_id),)).fetchone()
        if not team:
            return "没有这支编队"
        if int(team[2]) == int(user_id):
            return "指挥者不用邀请自己"
        if not same_region_group(who["region"], team[0]):
            return "不在同一组区服"
        if who["country"] and who["country"] != int(team[1]):
            return f"这个号的国家是{citydb.country_name(who['country']) or who['country']}"
        other = conn.execute(
            "SELECT team_id FROM war_member WHERE user_id=? AND team_id!=? "
            "AND IFNULL(status,'wait')!='out'",
            (int(user_id), int(team_id))).fetchone()
        if other:
            return "这个号已经在另一支编队里"
        here = conn.execute(
            "SELECT IFNULL(status,'wait') FROM war_member WHERE team_id=? AND user_id=?",
            (int(team_id), int(user_id))).fetchone()
        if here and here[0] == "in":
            return "已经在这支编队里"
        if here and here[0] == "wait":
            return "已经邀请过了"
        if here:
            conn.execute(
                "UPDATE war_member SET accept=0, status='wait' WHERE team_id=? AND user_id=?",
                (int(team_id), int(user_id)))
        else:
            conn.execute(
                "INSERT INTO war_member(team_id, user_id, accept, status) VALUES (?,?,0,'wait')",
                (int(team_id), int(user_id)))
        conn.commit()
        title = team[3] or _TEAM_NAME
    finally:
        conn.close()
    citydb.note_desk_text(f"收到编队「{title}」的邀请", int(user_id))
    return ""


def set_member(team_id, user_id, on) -> str:
    if on:
        return _invite_id(team_id, user_id)
    return kick(team_id, user_id)


def order(team_id, op, city_id, user_ids=None, page=0, uid="", actor_id=0, solo=False) -> tuple:
    """让接受了指挥的队员做同一件事。不指定人时组织者自己总是做。

    user_ids 有值时只调动这些人，组织者没被点到就不做。
    uid 有值时按现有攻打订单打这一人。solo 时只打这一人：带了 user_ids 就只调动这些人，否则只用当前登录的这个号。
    返回 (错误, 每人一行的说明)。
    """
    op = str(op or "")
    if op not in _OPS:
        return "没有这个操作", []
    uid = str(uid or "").strip()
    if uid and (op != "attack" or not uid.isdigit()):
        return "UID 不对", []
    if op != "attack":
        uid = ""
    solo = bool(solo) and bool(uid)
    if solo:
        try:
            actor_id = int(actor_id or 0)
        except (TypeError, ValueError):
            return "当前登录的号不对", []
        if actor_id <= 0:
            return "当前登录的号不对", []
        if user_ids is None:
            user_ids = [actor_id]
    picked = None
    if user_ids is not None:
        if isinstance(user_ids, (str, int)):
            user_ids = [user_ids]
        if not isinstance(user_ids, (list, tuple)):
            return "成员不对", []
        picked = []
        for raw in user_ids:
            try:
                member_id = int(raw)
            except (TypeError, ValueError):
                return "成员不对", []
            if member_id > 0 and member_id not in picked:
                picked.append(member_id)
        if not picked:
            return "先选要调动的人", []
    try:
        page = int(page or 0)
    except (TypeError, ValueError):
        return "页码不对", []
    if page < 0 or page > 2000:
        return "页码不对", []
    if op != "open":
        page = 0
    try:
        team_id = int(team_id)
        city_id = int(city_id or 0)
    except (TypeError, ValueError):
        return "编队或城市不对", []
    team = _team_row(team_id)
    if not team:
        return "没有这支编队", []
    if team["task"] == "pause":
        return "编队任务暂停着，先继续", []
    if team["task"] != "run" and op != "open" and not solo:
        return "先开始编队任务", []
    if op != "morale" and city_id <= 0:
        return "要选一座城", []
    if op in ("attack", "clear"):
        owner = int((citydb.city_map().get(city_id) or {}).get("owner") or 0)
        if owner == int(team["country_id"]) and not uid:
            return "这是己方城市", []
        if op == "attack" and picked is None:
            citydb.clear_team_hits(team_id)
    members = _member_rows(team_id)
    if not members and not solo:
        return "队里还没有人", []
    wanted = set(picked or [])
    lines = []
    seen = {}
    seen_ids = set()
    for who in members:
        if wanted and who["id"] not in wanted:
            continue
        seen_ids.add(who["id"])
        name = who["username"] or str(who["id"])
        if who["state"] == "out":
            lines.append(f"{name}：已退出，跳过")
            continue
        if who["id"] != int(team["organizer_id"]) and who["state"] != "in":
            lines.append(f"{name}：等待加入，跳过")
            continue
        if who["country"] and who["country"] != int(team["country_id"]):
            got = citydb.country_name(who["country"]) or who["country"]
            lines.append(f"{name}：国家是{got}，和编队不是一个国家，跳过")
            continue
        qq = who["qq"]
        if qq and qq in seen:
            other, why = seen[qq]
            if why:
                lines.append(f"{name}：和{other}共用攻打 QQ，{why}")
            else:
                lines.append(f"{name}：和{other}共用攻打 QQ，跟着这一条一起做")
            continue
        why = citydb.request_desk(who["id"], op, city_id, page, uid, "lead")
        if qq:
            seen[qq] = (name, why)
        if why:
            lines.append(f"{name}：{why}")
        else:
            lines.append(f"{name}：已排队，{_OPS[op]}" + (f" {uid}" if uid else ""))
    touch_team_op(team_id)
    if solo and actor_id not in seen_ids and actor_id in (picked or []):
        why = citydb.request_desk(actor_id, op, city_id, page, uid, "lead")
        name = citydb.username_of(actor_id) or str(actor_id)
        if why:
            lines.append(f"{name}：{why}")
        else:
            lines.append(f"{name}：已排队，{_OPS[op]} {uid}")
    elif wanted:
        for member_id in picked:
            if member_id not in seen_ids:
                lines.append(f"{member_id}：不在这支编队里")
    return "", lines


def _run_move(rec, sock, config, beater, city, country_war):
    label = _label(city)
    citydb.note_desk_text(f"正在移动到 {label}")
    with _lane():
        out = country_war.walk_to(
            rec, sock, config, city, beat=beater,
            march_only=True, enter_target=True)
    _note_walk(label, out, "已移动到", "移动到")
    _note_here(out)


def _run_morale(rec, sock, config, country_war):
    my = _country(rec, config, country_war)
    if not my:
        citydb.note_desk_text("读不到自己的国家，不能补士气")
        return
    with _lane():
        power, loc, _times, panel = country_war._panel(sock, rec, my)
        morale = country_war._read_path(panel, country_war.F_MORALE) if isinstance(panel, dict) else None
        _remember_here(loc, power, morale)
        if not isinstance(loc, int) or isinstance(loc, bool) or loc <= 0:
            citydb.note_desk_text("读不到当前所在城市，不能补士气")
            return
        spot = _label(loc)
        if not country_war._supply_city(my, loc):
            citydb.note_desk_text(f"人在 {spot}，不在首都和相邻城，不能用体力补士气")
            return
        if isinstance(morale, int) and not isinstance(morale, bool) and morale >= country_war.MORALE_CAP:
            citydb.note_desk_text(f"人在 {spot}，士气已经是满的")
            return
        if not isinstance(power, int) or isinstance(power, bool) or power <= country_war.SUPPLY_AP:
            shown = power if isinstance(power, int) and not isinstance(power, bool) else "未知"
            citydb.note_desk_text(f"人在 {spot}，体力 {shown}，要大于 {country_war.SUPPLY_AP} 才能补士气")
            return
        filled = country_war._fill_morale(sock, rec, power, morale)
        if filled is None:
            citydb.note_desk_text(f"人在 {spot}，补充士气没成功")
            return
        power2, loc2, _times2, panel2 = country_war._panel(sock, rec, my)
        morale2 = country_war._read_path(panel2, country_war.F_MORALE) if isinstance(panel2, dict) else filled
        _remember_here(loc2 or loc, power2, morale2 if isinstance(morale2, int) else filled)
        citydb.note_desk_text(f"在 {spot} 用体力补了士气，现在 {filled}")


def _run_attack(rec, sock, config, beater, city, country_war):
    from . import desk_fight
    desk_fight.run_attack(rec, sock, config, beater, city, country_war)


def _run_clear(rec, sock, config, beater, city, uid="", again=False):
    from . import desk_fight
    desk_fight.run_clear(rec, sock, config, beater, city, uid, again)


def bind_fight_io(rec, sock, config):
    """进攻线程带上当前连接。冷却里插入打开时用。返回换之前的。"""
    prev = getattr(_fight_io, "ctx", None)
    _fight_io.ctx = None if rec is None else (rec, sock, config)
    return prev


def open_on_cooldown() -> bool:
    """进攻冷却里插入打开。只做还没领走的 open，做完回到原来的进攻。

    同一账号连续点开时，后一次盖掉还没执行的前一次。正在打开时又来了新的，
    回到进攻前先做最新的那一次。移动、攻打、清城仍留在信号上。
    """
    ctx = getattr(_fight_io, "ctx", None)
    if not ctx:
        return False
    rec, sock, config = ctx
    from . import country_war

    opened = False
    try:
        while True:
            if not citydb.desk_open_ready():
                break
            if citydb.fight_hold() or country_war._manual_stop():
                break
            city, page = citydb.take_open_desk()
            if city <= 0:
                break
            try:
                _open_city(rec, sock, config, city, country_war, page)
            except OSError:
                citydb.restore_desk("open", city, page)
                raise
            except Exception:
                citydb.note_desk_text(f"{city} 打开失败")
                break
            opened = True
    finally:
        citydb.release_open_desk()
    return opened


def _open_city(rec, sock, config, city, country_war, page=0):
    try:
        page = max(0, int(page or 0))
    except (TypeError, ValueError):
        page = 0
    label = _label(city)
    citydb.note_desk_text(f"正在打开 {label} 第 {page + 1} 页")
    my = _country(rec, config, country_war)
    with _lane():
        out = country_war.list_city_players(
            rec, sock, config, city, country=my or 0,
            start_page=page, end_page=page)
    why = str((out or {}).get("原因") or "").strip()
    players = []
    seen = 0
    for row in (out or {}).get("玩家") or []:
        if not isinstance(row, dict):
            continue
        seen += 1
        uid = str(row.get("uid") or "")
        vip = row.get("vipLevel")
        office = row.get("officerPosition")
        country = row.get("countryID")
        players.append({
            "uid": uid,
            "name": row.get("name") or "",
            "lvl": row.get("lvl") or 0,
            "morale": row.get("morale") or 0,
            "vip": bool(isinstance(vip, int) and not isinstance(vip, bool) and vip > 0),
            "officer": office if isinstance(office, int) and not isinstance(office, bool) else 0,
            "power": row.get("combatPowerValue") or 0,
            "country": int(country) if isinstance(country, int) and not isinstance(country, bool) else 0,
        })
    owner = (out or {}).get("owner")
    owner_id = int(owner) if isinstance(owner, int) and not isinstance(owner, bool) else 0
    count = (out or {}).get("userCnt")
    if owner_id:
        citydb.record_occupy(city, owner_id, count if isinstance(count, int) else None)
    total = count if isinstance(count, int) and not isinstance(count, bool) else None
    if why:
        note = why
    elif total is None:
        note = f"第 {page + 1} 页看到 {len(players)} 人"
    else:
        note = f"城里共 {total} 人，第 {page + 1} 页看到 {len(players)} 人"
    citydb.save_desk_look({
        "city": city,
        "name": citydb.city_name(city) or "",
        "owner": owner_id,
        "owner_name": citydb.country_name(owner_id) if owner_id else "",
        "count": total,
        "page": page,
        "full": seen >= 15,
        "players": players,
        "note": note,
    })
    citydb.note_desk_text(f"打开 {label}：{note}")


def run_command(rec, sock, config, beater, op: str, city: int, page: int = 0, uid: str = "", again=False) -> None:
    """攻打线程已经领走的一条指挥。连接断了照旧把 OSError 抛出去。"""
    from . import country_war

    op = str(op or "")
    city = int(city or 0)
    uid = str(uid or "").strip()
    try:
        page = max(0, int(page or 0))
    except (TypeError, ValueError):
        page = 0
    citydb.note_desk_driving(True)
    try:
        held = citydb.fight_hold()
        if held:
            citydb.note_desk_text(held)
            return
        if op == "move":
            _run_move(rec, sock, config, beater, city, country_war)
        elif op == "morale":
            _run_morale(rec, sock, config, country_war)
        elif op == "open":
            _open_city(rec, sock, config, city, country_war, page)
        elif op == "attack" and uid:
            _run_clear(rec, sock, config, beater, city, uid, again)
        elif op == "attack":
            _run_attack(rec, sock, config, beater, city, country_war)
        elif op == "clear":
            _run_clear(rec, sock, config, beater, city)
    finally:
        citydb.note_desk_driving(False)
        citydb.clear_desk_run()


def _lane():
    from . import daily
    return daily.lane_hold()


def _country(rec, config, country_war) -> int:
    conf = config.get("国战") or {}
    try:
        country = int(conf.get("自己国家ID") or 0)
    except (TypeError, ValueError):
        country = 0
    if country <= 0:
        country = country_war._daily.read_my_country(rec) or 0
    return int(country or 0)


def _label(city) -> str:
    try:
        cid = int(city or 0)
    except (TypeError, ValueError):
        return ""
    name = citydb.city_name(cid) if cid else ""
    return f"{cid} {name}".strip()


def _note_walk(label, out, done, verb):
    why = str((out or {}).get("停止原因") or "").strip()
    landed = int((out or {}).get("走到") or 0)
    target = int((out or {}).get("目标") or 0)
    if why:
        citydb.note_desk_text(f"{verb} {label} 时停下：{why}")
    elif landed == target:
        steps = int((out or {}).get("步数") or 0)
        if steps <= 0:
            citydb.note_desk_text(f"人已经在 {label}")
        else:
            citydb.note_desk_text(f"{done} {label}")
    else:
        citydb.note_desk_text(f"朝 {label} 走了，停在 {_label(landed)}")


def _note_here(out):
    landed = int((out or {}).get("走到") or 0)
    if landed > 0:
        citydb.note_attack_here(landed)


def _remember_here(loc, power, morale):
    if isinstance(loc, int) and not isinstance(loc, bool) and loc > 0:
        citydb.note_attack_here(loc, power=power, morale=morale)


def _accounts() -> list:
    conn = citydb.connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT id, username, IFNULL(region,0), IFNULL(game_country,0), "
            "IFNULL(attack_qq,''), IFNULL(card_max,100), IFNULL(away_morale,100) "
            "FROM app_user "
            "WHERE IFNULL(attack_qq,'')!='' ORDER BY id"
        ).fetchall()
    finally:
        conn.close()
    out = []
    from . import desk_qr
    for uid, username, region, country, qq, cards, away in rows:
        if desk_qr.is_guest(uid):
            continue
        status = citydb.attack_status(int(uid))
        here = str(status.get("here") or "")
        here_id = int(here.split(" ", 1)[0]) if here.split(" ", 1)[0].isdigit() else 0
        out.append({
            "id": int(uid),
            "username": username or "",
            "region": int(region or 0),
            "country": int(country or 0),
            "country_name": citydb.country_name(int(country or 0)) if int(country or 0) else "",
            "qq": str(qq or ""),
            "online": bool(status.get("online")),
            "paused": bool(status.get("paused")),
            "detail": status.get("detail") or "",
            "here": here,
            "here_id": here_id,
            "morale": status.get("morale"),
            "power": status.get("power"),
            "card_max": int(cards if cards is not None else 100),
            "away_morale": int(away if away is not None else 100),
            "desk_note": status.get("desk_note") or "",
            "look": citydb.load_desk_look(int(uid)),
        })
    return out


def _account_row(user_id: int):
    conn = citydb.connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT id, username, IFNULL(region,0), IFNULL(game_country,0), "
            "IFNULL(attack_qq,'') FROM app_user WHERE id=?",
            (int(user_id),)).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    return {
        "id": int(row[0]),
        "username": row[1] or "",
        "region": int(row[2] or 0),
        "country": int(row[3] or 0),
        "qq": str(row[4] or ""),
    }


def _team_row(team_id: int):
    conn = citydb.connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT id, region, country_id, organizer_id, IFNULL(name,''), "
            "IFNULL(task,'idle') FROM war_team WHERE id=?",
            (int(team_id),)).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    task = row[5] if row[5] in ("run", "pause", "idle") else "idle"
    return {
        "id": int(row[0]),
        "region": int(row[1] or 0),
        "country_id": int(row[2] or 0),
        "organizer_id": int(row[3] or 0),
        "name": row[4] or _TEAM_NAME,
        "task": task,
    }


def _member_rows(team_id: int) -> list:
    conn = citydb.connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT u.id, u.username, IFNULL(u.region,0), IFNULL(u.game_country,0), "
            "IFNULL(u.attack_qq,''), IFNULL(m.status,'wait'), IFNULL(u.card_max,100), "
            "IFNULL(m.held,0) "
            "FROM war_member m JOIN app_user u ON u.id=m.user_id "
            "WHERE m.team_id=? ORDER BY u.id",
            (int(team_id),)).fetchall()
    finally:
        conn.close()
    return [{
        "id": int(row[0]),
        "username": row[1] or "",
        "region": int(row[2] or 0),
        "country": int(row[3] or 0),
        "qq": str(row[4] or ""),
        "state": row[5] if row[5] in ("wait", "in", "out") else "wait",
        "cards": int(row[6] if row[6] is not None else 100),
        "held": bool(row[7]),
    } for row in rows]


def _place(who, status) -> dict:
    """当前城市，以及这个号配置的最多恢复卡。城市用状态里已经记下的位置。"""
    here = str(status.get("here") or "")
    head = here.split(" ", 1)[0]
    here_id = int(head) if head.isdigit() else 0
    return {
            "here": here,
            "here_id": here_id,
            "cards": int(who.get("cards") if who.get("cards") is not None else 100),
            "desk_note": status.get("desk_note") or "",
        }


def _seat(state) -> str:
    if state == "out":
        return "已退出"
    if state != "in":
        return "等待加入"
    return "已加入"


def _task_text(task) -> str:
    return {"run": "进行中", "pause": "已暂停"}.get(task, "未开始")


def _roster(team_id, organizer_id) -> list:
    out = []
    for who in _member_rows(team_id):
        status = citydb.attack_status(who["id"])
        online = bool(status.get("online"))
        if not online:
            presence = "离线"
        elif status.get("paused"):
            presence = "在线 · 攻打暂停"
        else:
            presence = "在线"
        out.append({
            "id": who["id"],
            "user_id": who["id"],
            "username": who["username"],
            "state": who["state"],
            "status": _seat(who["state"]),
            "online": online,
            "presence": presence,
            "organizer": who["id"] == int(organizer_id),
            "held": bool(who.get("held")) and who["state"] == "in",
            "country": who["country"],
            "country_name": citydb.country_name(who["country"]) or "",
            **_place(who, status),
        })
    return out


_SEAT_WAIT = 1.0
_seat_at = {}
_seat_box = {}


def _stored_spots(team_id) -> list:
    """只读保活已经记下的城市。同一秒里多开的页面共用这一次结果。"""
    members = _member_rows(team_id)
    conn = citydb.connect(readonly=True)
    try:
        rows = []
        for who in members:
            here_id, here = citydb.stored_attack_here(who["id"], conn=conn)
            rows.append({
                "id": who["id"],
                "here": here,
                "here_id": here_id,
                "cards": who["cards"],
            })
        return rows
    finally:
        conn.close()


def seats(team_id) -> dict:
    """编队成员当前城市和配置的恢复卡。不向游戏重读面板。"""
    try:
        team_id = int(team_id)
    except (TypeError, ValueError):
        return {"roster": []}
    if team_id <= 0:
        return {"roster": []}
    now = time.monotonic()
    last = _seat_at.get(team_id)
    if last is not None and now - last < _SEAT_WAIT and team_id in _seat_box:
        return _seat_box[team_id]
    if not _team_row(team_id):
        return {"roster": []}
    payload = {"roster": _stored_spots(team_id)}
    _seat_at[team_id] = now
    _seat_box[team_id] = payload
    return payload


def own_team_id(user_id) -> int:
    """这个号已加入的编队。还在等待或没入队是 0。"""
    row = _active_row(user_id)
    if not row or row[5] != "in":
        return 0
    return int(row[0])


def own_seats(user_id) -> dict:
    """已加入队员看自己编队的城市和恢复卡。没入队则空。"""
    return seats(own_team_id(user_id))


def own_hits(user_id, page=1, who="", result="", q="") -> dict:
    """已加入队员看自己编队的现场战报。没入队则空。"""
    return citydb.list_desk_hits(own_team_id(user_id), page, who, result, q)


def _open_note(note) -> bool:
    return "打开" in str(note or "")


def _hide_others_open(roster, user_id, lead) -> None:
    """队员页不跟别人的打开状态和名单。攻打、移动这些说明仍给全队看。"""
    if lead:
        return
    uid = int(user_id)
    for member in roster or []:
        if int(member.get("id") or 0) == uid:
            continue
        if _open_note(member.get("desk_note")):
            member["desk_note"] = ""
        if "look" in member:
            member["look"] = {}


def own_map(user_id) -> dict:
    """已加入的人看自己编队的地图。没入队则空。"""
    team_id = own_team_id(user_id)
    if not team_id:
        return {"cities": [], "width": 320, "height": 180, "team": None, "countries": []}
    graph = citydb.city_map()
    cities, width, height = layout_cities(graph)
    team = None
    for row in _teams():
        if row["id"] == team_id:
            team = row
            break
    spots = {item["id"]: item for item in seats(team_id).get("roster") or []}
    lead = bool(team and int(team.get("organizer_id") or 0) == int(user_id))
    if team:
        for member in team.get("roster") or []:
            spot = spots.get(member["id"]) or {}
            if spot.get("here"):
                member["here"] = spot["here"]
            if spot.get("here_id"):
                member["here_id"] = spot["here_id"]
            status = citydb.attack_status(member["id"])
            member["desk_note"] = status.get("desk_note") or ""
            member["look"] = citydb.load_desk_look(member["id"])
        _hide_others_open(team.get("roster"), user_id, lead)
    return {
        "cities": cities,
        "width": width,
        "height": height,
        "team": team,
        "countries": _countries(),
        "self": int(user_id),
        "lead": lead,
    }


def own_notice(user_id) -> dict:
    """队员被指挥者抢占时的一次提示。取走就没有了。"""
    return {"text": citydb.take_desk_preempt(user_id)}


def lead_command(user_id, op, city_id, user_ids=None, page=0, uid="", solo=False) -> tuple:
    """指挥者在自己的组队页下指令。打开城市只排指挥者自己。"""
    team_id = _led_by(user_id)
    if not team_id:
        return "你不是编队的指挥者", []
    if str(op or "") == "open":
        user_ids = [int(user_id)]
    return order(team_id, op, city_id, user_ids, page, uid, user_id, solo)


def member_act(user_id, op, city_id, page=0, uid="", solo=False, again=False) -> str:
    """队员自己移动、打开城市或单人攻击。低于指挥者。成功返回空字符串。

    指挥者正在调动时，打开城市和翻页仍可排上，不换掉指挥者那一条。
    """
    op = str(op or "")
    uid = str(uid or "").strip()
    solo = bool(solo)
    if op == "attack" and uid and not solo:
        return "队员不能一起进攻"
    if op not in ("move", "attack", "open"):
        return "只能移动、打开或单人攻击"
    try:
        user_id = int(user_id)
        city_id = int(city_id or 0)
        page = int(page or 0)
    except (TypeError, ValueError):
        return "城市不对"
    if page < 0:
        return "页码不对"
    if op != "open":
        page = 0
    if uid and (op != "attack" or not uid.isdigit()):
        return "UID 不对"
    if op != "attack":
        uid = ""
    row = _active_row(user_id)
    if not row or row[5] != "in":
        return "还没加入编队"
    if int(row[3]) == user_id:
        return "指挥者请用指挥操作"
    team = _team_row(int(row[0]))
    if not team:
        return "没有这支编队"
    if team["task"] == "pause":
        return "编队任务暂停着，先继续"
    if team["task"] != "run" and op != "open" and not (solo and uid):
        return "先开始编队任务"
    if city_id <= 0:
        return "要选一座城"
    if op == "attack" and not uid:
        owner = int((citydb.city_map().get(city_id) or {}).get("owner") or 0)
        if owner == int(team["country_id"]):
            return "这是己方城市"
    why = citydb.request_desk(user_id, op, city_id, page, uid, "self", bool(again) and bool(solo) and bool(uid))
    if not why:
        touch_team_op(int(row[0]))
    return why


def _teams() -> list:
    conn = citydb.connect(readonly=True)
    try:
        teams = conn.execute(
            "SELECT id, region, country_id, organizer_id, IFNULL(name,''), "
            "IFNULL(task,'idle') FROM war_team ORDER BY id"
        ).fetchall()
    finally:
        conn.close()
    out = []
    for team_id, region, country_id, organizer_id, name, task in teams:
        task = task if task in ("run", "pause", "idle") else "idle"
        roster = _roster(team_id, organizer_id)
        out.append({
            "id": int(team_id),
            "name": name or _TEAM_NAME,
            "region": int(region or 0),
            "country_id": int(country_id or 0),
            "country_name": citydb.country_name(int(country_id or 0)),
            "organizer_id": int(organizer_id or 0),
            "task": task,
            "task_text": _task_text(task),
            "members": [item["id"] for item in roster if item["state"] == "in"],
            "roster": roster,
        })
    return out


def _active_row(user_id):
    conn = citydb.connect(readonly=True)
    try:
        return conn.execute(
            "SELECT t.id, t.region, t.country_id, t.organizer_id, IFNULL(t.name,''), "
            "IFNULL(m.status,'wait'), IFNULL(o.username,''), IFNULL(t.task,'idle') "
            "FROM war_member m JOIN war_team t ON t.id=m.team_id "
            "LEFT JOIN app_user o ON o.id=t.organizer_id "
            "WHERE m.user_id=? AND IFNULL(m.status,'wait')!='out' "
            "ORDER BY t.id DESC LIMIT 1",
            (int(user_id),)).fetchone()
    finally:
        conn.close()


def touch_team_op(team_id) -> None:
    """编队有操作时刷新空闲计时。"""
    try:
        team_id = int(team_id)
    except (TypeError, ValueError):
        return
    if team_id <= 0:
        return
    conn = citydb.connect()
    try:
        conn.execute(
            "UPDATE war_team SET last_op_at=? WHERE id=?",
            (citydb.now_ts(), team_id))
        conn.commit()
    finally:
        conn.close()


def touch_user_op(user_id) -> None:
    row = _active_row(user_id)
    if row and row[5] == "in":
        touch_team_op(row[0])


def squad_busy_text(user_id) -> str:
    """这个号被进行中或暂停的国战组队占着时，给手动任务看的提示。"""
    return _SQUAD_BUSY if citydb.squad_holds(user_id) else ""


def end_idle_teams() -> None:
    """任务进行中且超过空闲分钟没有操作，自动结束任务。队员还在。"""
    conn = citydb.connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT id, IFNULL(last_op_at,'') FROM war_team WHERE IFNULL(task,'idle')='run'"
        ).fetchall()
    finally:
        conn.close()
    now = time.time()
    for team_id, last_op in rows:
        stamp = str(last_op or "").strip()
        if not stamp:
            touch_team_op(team_id)
            continue
        try:
            then = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=timezone.utc).timestamp()
        except ValueError:
            touch_team_op(team_id)
            continue
        if now - then >= _IDLE_END_SEC:
            set_task(team_id, "idle")
            for who in _member_rows(team_id):
                if who["state"] == "in":
                    citydb.note_desk_text(
                        f"编队任务超过 {_IDLE_END_MINUTES} 分钟没有操作，已自动结束",
                        who["id"])


def command_of(user_id) -> dict:
    """这个号还在的编队或邀请。已经退出则空。"""
    end_idle_teams()
    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        return {}
    row = _active_row(user_id)
    if not row:
        return {}
    country_id = int(row[2] or 0)
    organizer_id = int(row[3] or 0)
    state = row[5] if row[5] in ("wait", "in") else "wait"
    task = row[7] if row[7] in ("run", "pause", "idle") else "idle"
    roster = _roster(row[0], organizer_id)
    _hide_others_open(roster, user_id, organizer_id == user_id)
    return {
        "team_id": int(row[0]),
        "name": row[4] or _TEAM_NAME,
        "region": int(row[1] or 0),
        "country_id": country_id,
        "country_name": citydb.country_name(country_id),
        "organizer_id": organizer_id,
        "organizer": row[6] or "指挥者",
        "self": organizer_id == user_id,
        "state": state,
        "accept": state == "in",
        "task": task,
        "task_text": _task_text(task),
        "roster": roster,
    }


def _led_by(user_id):
    """这个号指挥的编队。不是指挥者返回 0。"""
    row = _active_row(user_id)
    if not row or int(row[3]) != int(user_id) or row[5] != "in":
        return 0
    return int(row[0])


def setup_own(user_id) -> dict:
    """没编队时创建编队要用的区号、国家和国家列表。"""
    who = _account_row(user_id) or {}
    country = int(who.get("country") or 0)
    return {
        "region": int(who.get("region") or 0),
        "country": country,
        "country_name": citydb.country_name(country) if country else "",
        "qq": bool(who.get("qq")),
        "countries": _countries(),
    }


def create_own(user_id, country_id, name=_TEAM_NAME) -> str:
    """当前登录号自己当指挥者创建编队。成功返回空字符串。"""
    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        return "没有这个账号"
    if _active_row(user_id):
        return "这个号已经在一支编队里"
    who = _account_row(user_id)
    if who and who["country"] and not country_id:
        country_id = who["country"]
    return create_team(user_id, country_id, name)


def drop_own(user_id) -> str:
    """指挥者解散自己的编队。成功返回空字符串。"""
    team_id = _led_by(user_id)
    if not team_id:
        return "你不是编队的指挥者"
    return drop_team(team_id)


def handoff_own(user_id, member_id) -> str:
    """指挥者把指挥权交给同一编队里已加入的成员。成功返回空字符串。"""
    team_id = _led_by(user_id)
    if not team_id:
        return "你不是编队的指挥者"
    try:
        user_id = int(user_id)
        member_id = int(member_id)
    except (TypeError, ValueError):
        return "成员不对"
    if member_id <= 0:
        return "要选一个已加入的成员"
    if member_id == user_id:
        return "不能移交给自己"
    conn = citydb.connect()
    try:
        row = conn.execute(
            "SELECT IFNULL(status,'wait') FROM war_member WHERE team_id=? AND user_id=?",
            (team_id, member_id)).fetchone()
        if not row:
            return "这个号不在这支编队里"
        if row[0] != "in":
            return "只能移交给已加入的成员"
        conn.execute(
            "UPDATE war_team SET organizer_id=? WHERE id=?",
            (member_id, team_id))
        conn.commit()
    finally:
        conn.close()
    title = (_team_row(team_id) or {}).get("name") or _TEAM_NAME
    citydb.note_desk_text(f"已把编队「{title}」的指挥权交给对方", user_id)
    citydb.note_desk_text(f"你现在指挥编队「{title}」", member_id)
    touch_team_op(team_id)
    return ""


def invite_own(user_id, username) -> str:
    team_id = _led_by(user_id)
    if not team_id:
        return "你不是编队的指挥者"
    return invite(team_id, username)


def kick_own(user_id, member_id) -> str:
    team_id = _led_by(user_id)
    if not team_id:
        return "你不是编队的指挥者"
    return kick(team_id, member_id)


def rename_own(user_id, name) -> str:
    team_id = _led_by(user_id)
    if not team_id:
        return "你不是编队的指挥者"
    return rename_team(team_id, name)


def set_task(team_id, state) -> str:
    """开始、暂停或结束编队任务。结束不散伙，队员还在。成功返回空字符串。"""
    state = str(state or "")
    if state not in ("run", "pause", "idle"):
        return "没有这个操作"
    try:
        team_id = int(team_id)
    except (TypeError, ValueError):
        return "没有这支编队"
    conn = citydb.connect()
    try:
        row = conn.execute(
            "SELECT IFNULL(task,'idle') FROM war_team WHERE id=?",
            (team_id,)).fetchone()
        if not row:
            return "没有这支编队"
        current = row[0] if row[0] in ("run", "pause", "idle") else "idle"
        if state == current:
            if state == "run":
                return "编队任务已经在进行"
            if state == "pause":
                return "编队任务已经暂停"
            return "编队任务还没开始"
        if state == "pause" and current != "run":
            return "编队任务还没开始"
        conn.execute(
            "UPDATE war_team SET task=?, last_op_at=? WHERE id=?",
            (state, citydb.now_ts(), team_id))
        conn.commit()
    finally:
        conn.close()
    note = {
        ("idle", "run"): "编队任务开始，自己的攻打和日常先停",
        ("pause", "run"): "编队任务继续",
        ("run", "pause"): "编队任务暂停，自己的任务仍停着",
        ("run", "idle"): "编队任务结束，自己的任务可以继续",
        ("pause", "idle"): "编队任务结束，自己的任务可以继续",
    }.get((current, state), "")
    if state == "run" and current == "idle":
        citydb.clear_team_hits(team_id)
    for who in _member_rows(team_id):
        if who["state"] != "in":
            continue
        if state == "idle":
            citydb.clear_desk(who["id"])
            citydb.clear_member_pause(who["id"])
            if current in ("run", "pause"):
                citydb.mark_attack_resume(who["id"])
        if note:
            citydb.note_desk_text(note, who["id"])
    if state == "idle" and current in ("run", "pause"):
        from . import desk_qr
        desk_qr.release_after_task(team_id)
    return ""


def set_task_own(user_id, state) -> str:
    team_id = _led_by(user_id)
    if not team_id:
        return "你不是编队的指挥者"
    return set_task(team_id, state)


def set_member_hold(team_id, user_id, on) -> str:
    """指挥者暂停或启动一个队员正在进行的任务。成功返回空字符串。"""
    on = str(on).lower() in ("1", "true", "on", "yes", "pause") if not isinstance(on, bool) else on
    try:
        team_id = int(team_id)
        user_id = int(user_id)
    except (TypeError, ValueError):
        return "编队或账号不对"
    team = _team_row(team_id)
    if not team:
        return "没有这支编队"
    if team["task"] not in ("run", "pause"):
        return "编队任务还没开始"
    if int(team["organizer_id"]) == user_id:
        return "不能暂停指挥者自己"
    who = None
    for row in _member_rows(team_id):
        if row["id"] == user_id:
            who = row
            break
    if not who:
        return "这个号不在这支编队里"
    if who["state"] != "in":
        return "只能暂停已加入的队员"
    if on and who.get("held"):
        return "这个队员已经暂停"
    if not on and not who.get("held"):
        return "这个队员没有暂停"
    conn = citydb.connect()
    try:
        conn.execute(
            "UPDATE war_member SET held=? WHERE team_id=? AND user_id=?",
            (1 if on else 0, team_id, user_id))
        conn.commit()
    finally:
        conn.close()
    if on:
        citydb.park_member_desk(user_id)
        citydb.note_desk_text("指挥者暂停了这个号的任务", user_id)
        citydb.poke_attack(user_id)
    else:
        citydb.unpark_member_desk(user_id)
        citydb.note_desk_text("指挥者启动了这个号的任务", user_id)
        citydb.poke_attack(user_id)
    touch_team_op(team_id)
    return ""


def set_member_hold_own(user_id, member_id, on) -> str:
    team_id = _led_by(user_id)
    if not team_id:
        return "你不是编队的指挥者"
    return set_member_hold(team_id, member_id, on)


def set_member_supply(team_id, user_id, cards, away_morale) -> str:
    """改已加入队员自己账号上的恢复卡上限和城外补士气。成功返回空字符串。

    恢复卡上限是 app_user.card_max，清城下单时读这个数。
    城外补士气是 app_user.away_morale，国战订单开始时按现有规则用。
    """
    try:
        team_id = int(team_id)
        user_id = int(user_id)
    except (TypeError, ValueError):
        return "没有这个队员"
    who = None
    for row in _member_rows(team_id):
        if row["id"] == user_id:
            who = row
            break
    if not who:
        return "没有这个队员"
    if who["state"] != "in":
        return "只有已加入的队员能改"
    _, why = citydb._parse_away_morale(away_morale)
    if why:
        return why
    why = citydb.set_attack_cards(user_id, cards)
    if why:
        return why
    why = citydb.set_away_morale(user_id, away_morale)
    if why:
        return why
    _seat_at.pop(team_id, None)
    _seat_box.pop(team_id, None)
    return ""


def set_accept(user_id, on) -> str:
    """接受邀请就入队。拒绝或退出记成已退出。成功返回空字符串。"""
    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        return "没有这个账号"
    on = str(on).lower() in ("1", "true", "on", "yes") if not isinstance(on, bool) else on
    conn = citydb.connect()
    try:
        row = conn.execute(
            "SELECT t.id, t.organizer_id, IFNULL(m.status,'wait'), IFNULL(t.name,''), "
            "IFNULL(t.task,'idle') "
            "FROM war_member m JOIN war_team t ON t.id=m.team_id "
            "WHERE m.user_id=? AND IFNULL(m.status,'wait')!='out' "
            "ORDER BY t.id DESC LIMIT 1",
            (user_id,)).fetchone()
        if not row:
            return "没有这份邀请"
        team_id = int(row[0])
        if int(row[1]) == user_id:
            return "指挥者不用接受自己的邀请"
        title = row[3] or _TEAM_NAME
        was_in = row[2] == "in"
        was_held = was_in and row[4] in ("run", "pause")
        if on:
            conn.execute(
                "UPDATE war_member SET accept=1, status='in' WHERE user_id=? "
                "AND IFNULL(status,'wait')!='out'",
                (user_id,))
        else:
            conn.execute(
                "UPDATE war_member SET accept=0, status='out' WHERE user_id=? "
                "AND IFNULL(status,'wait')!='out'",
                (user_id,))
        conn.commit()
    finally:
        conn.close()
    citydb.clear_team_hits(team_id)
    if on:
        citydb.note_desk_text(f"已加入编队「{title}」", user_id)
    else:
        citydb.clear_desk(user_id)
        citydb.clear_member_pause(user_id)
        if was_held:
            citydb.mark_attack_resume(user_id)
        citydb.note_desk_text("已退出编队" if was_in else "已拒绝邀请", user_id)
    touch_team_op(team_id)
    return ""


def strategy_who(actor_id, target_id=0):
    """谁的策略可以看、可以改。自己总能改自己的。指挥者可以改已加入队员的。"""
    try:
        actor_id = int(actor_id)
    except (TypeError, ValueError):
        return 0, "没有这个账号"
    if actor_id <= 0:
        return 0, "没有这个账号"
    try:
        target_id = int(target_id or 0)
    except (TypeError, ValueError):
        return 0, "没有这个账号"
    if target_id <= 0 or target_id == actor_id:
        return actor_id, ""
    team_id = _led_by(actor_id)
    if not team_id:
        return 0, "只能改自己的攻打策略"
    for row in _member_rows(team_id):
        if row["id"] == target_id and row["state"] == "in":
            return target_id, ""
    return 0, "这个号不在这支编队里"


def own_strategy(user_id) -> dict:
    """这个号自己的攻打策略。只读自己的。"""
    saved = citydb.clear_settings(user_id)
    hops = int(saved.get("retreat_hops") or _STRATEGY_HOPS_MIN)
    if hops < _STRATEGY_HOPS_MIN or hops > _STRATEGY_HOPS_MAX:
        hops = _STRATEGY_HOPS_MIN
    retreat_on = saved.get("retreat_mode") == "hops"
    morale_on = (not retreat_on) and int(saved.get("away_morale") or 0) > 0
    from . import desk_fight
    return {
        "prio_officer": bool(saved.get("prio_officer")),
        "prio_vip": bool(saved.get("prio_vip")),
        "officer_only": bool(saved.get("officer_only")),
        "morale_supply": morale_on,
        "retreat": retreat_on,
        "retreat_hops": hops,
        "away_morale": int(saved.get("away_morale") or 0),
        "card_max": desk_fight.card_cap(user_id),
        "user_id": int(user_id),
    }


def read_strategy(actor_id, target_id=0):
    """读自己或指挥者指定队员的策略。返回 (策略, 错误)。"""
    who, why = strategy_who(actor_id, target_id)
    if why:
        return {}, why
    return own_strategy(who), ""


def save_strategy(user_id, data) -> str:
    """保存自己或指挥者指定队员的攻打策略。成功返回空字符串。"""
    data = data if isinstance(data, dict) else {}
    user_id, why = strategy_who(user_id, data.get("user_id"))
    if why:
        return why
    saved = citydb.clear_settings(user_id)
    preset = str(data.get("preset") or "")
    if preset == "officer_guard":
        prio_officer, prio_vip, officer_only = True, False, True
    else:
        prio_officer = bool(data.get("prio_officer"))
        prio_vip = bool(data.get("prio_vip"))
        officer_only = bool(data.get("officer_only"))
    if preset == "officer_guard":
        retreat = saved.get("retreat_mode") == "hops"
        morale_supply = not retreat
    else:
        retreat = bool(data.get("retreat"))
        morale_supply = bool(data.get("morale_supply"))
    if retreat and morale_supply:
        return "补士气和撤退只选一种"
    if not retreat and not morale_supply:
        morale_supply = True
    hops = data.get("retreat_hops", saved.get("retreat_hops") or _STRATEGY_HOPS_MIN)
    try:
        hops = int(str(hops).strip())
    except (TypeError, ValueError, AttributeError):
        return "撤退座数要是 1 到 2"
    if hops < _STRATEGY_HOPS_MIN or hops > _STRATEGY_HOPS_MAX:
        if "retreat_hops" in data:
            return "撤退座数要是 1 到 2"
        hops = _STRATEGY_HOPS_MIN
    away = _STRATEGY_MORALE if morale_supply else 0
    mode = "hops" if retreat else "off"
    cards = data.get("card_max", None)
    if cards is not None and str(cards).strip() != "":
        try:
            n = int(str(cards).strip())
        except (TypeError, ValueError, AttributeError):
            return "恢复卡数量要是数字"
        if n < 0 or n > _CARD_CAP_MAX:
            return "恢复卡数量要是 0 到 999"
    why = citydb.set_clear_plan(
        user_id, saved.get("mode"), saved.get("page_from"), saved.get("page_to"),
        saved.get("priority"), saved.get("wait_min"), saved.get("scan_sec"),
        mode, hops, saved.get("retreat_city") or 0, saved.get("retreat_fail"),
        away, prio_vip, prio_officer, officer_only, saved.get("ap_card_line"))
    if why:
        return why
    if cards is not None and str(cards).strip() != "":
        why = citydb.set_attack_cards(user_id, cards)
        if why:
            return why
    touch_user_op(user_id)
    return ""


def _countries() -> list:
    conn = citydb.connect(readonly=True)
    try:
        rows = conn.execute("SELECT id, name FROM country ORDER BY id").fetchall()
    finally:
        conn.close()
    return [{"id": int(row[0]), "name": row[1] or ""} for row in rows]
