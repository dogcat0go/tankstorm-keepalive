# tankstorm-keepalive  Copyright (C) 2026 Dimlitter
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# 本程序是自由软件：你可以依据自由软件基金会发布的 GNU Affero 通用公共许可证
# （第 3 版，或你选择的任何更新版本）之条款，再分发和/或修改它。
# 本程序希望能有用，但不提供任何担保；甚至不含适销性或特定用途适用性的默示担保。
# 详见随附的 LICENSE 文件，或 <https://www.gnu.org/licenses/>。
"""编队扫码邀请：出 QQ 登录码、扫完入队、任务结束后只让扫码号下线。

指挥测试页调用这里。以后国战组队页也可以直接调用，不必把逻辑写进页面。
扫码的人用自己的手机 QQ 扫屏幕上的码。每个名额单独建一个网站账号，
扫上后绑到这个账号，再加入当前编队。
"""

import os
import secrets

from . import citydb
from .log import get_logger

log = get_logger()

# 一支编队最多几个扫码名额。
_INVITE_MAX = 3
_GUEST_TIER = "高级pro"
_GUEST_PASS_LEN = 24
_STATE_WAIT = "wait"
_STATE_IN = "in"
_STATE_HOLD = (
    "CREATE TABLE IF NOT EXISTS war_qr_invite ("
    "team_id INTEGER NOT NULL, "
    "slot INTEGER NOT NULL, "
    "user_id INTEGER NOT NULL, "
    "state TEXT NOT NULL, "
    "note TEXT NOT NULL DEFAULT '', "
    "PRIMARY KEY (team_id, slot))"
)
_ready = False


def invite_max() -> int:
    return _INVITE_MAX


def allowed(user) -> bool:
    """只有高级pro可以出扫码邀请。"""
    return bool(user) and citydb.base_tier((user or {}).get("tier") or "")


def is_guest(user_id) -> bool:
    try:
        user_id = int(user_id or 0)
    except (TypeError, ValueError):
        return False
    if user_id <= 0:
        return False
    _ensure()
    conn = citydb.connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT 1 FROM war_qr_invite WHERE user_id=? LIMIT 1",
            (user_id,)).fetchone()
    finally:
        conn.close()
    return bool(row)


def view(team_id) -> dict:
    """当前编队的扫码名额。没有编队时 slots 为空。"""
    _ensure()
    try:
        team_id = int(team_id or 0)
    except (TypeError, ValueError):
        team_id = 0
    slots = []
    if team_id > 0:
        for slot in range(1, _INVITE_MAX + 1):
            slots.append(_slot_view(team_id, slot))
    return {"max": _INVITE_MAX, "team_id": team_id, "slots": slots}


def start(config, team_id, slot) -> str:
    """给这个名额出一张 QQ 登录二维码。成功返回空字符串。"""
    _ensure()
    team, why = _team(team_id)
    if why:
        return why
    slot, why = _slot_no(slot)
    if why:
        return why
    user_id, why = _guest_for(team["id"], slot)
    if why:
        return why
    row = _slot_row(team["id"], slot)
    if row and row["state"] == _STATE_IN and citydb.attack_qq_of(user_id):
        return "这个名额已经扫上了"
    from .socket_keepalive import start_unbound_page_qr
    lead_qq = citydb.attack_qq_of(team["organizer_id"])
    team_id = team["id"]

    def accept_uin(uin):
        why = refuse_uin(team_id, uin, lead_qq)
        if why:
            _set_slot(team_id, slot, user_id, _STATE_WAIT, why)
        return why

    def on_bound(uin):
        return join_after_scan(team_id, slot, user_id, uin)

    start_unbound_page_qr(
        config or {}, user_id, accept_uin=accept_uin, on_bound=on_bound)
    _set_slot(team_id, slot, user_id, _STATE_WAIT, "")
    return ""


def qr_file(team_id, slot) -> str:
    """这个名额当前的二维码图片路径。没有则空。"""
    _ensure()
    try:
        team_id = int(team_id or 0)
    except (TypeError, ValueError):
        return ""
    slot, why = _slot_no(slot)
    if why or team_id <= 0:
        return ""
    row = _slot_row(team_id, slot)
    if not row:
        return ""
    path = citydb.page_login_path(row["user_id"])
    if path and os.path.isfile(path):
        return path
    return ""


def refuse_uin(team_id, uin, lead_qq="") -> str:
    """扫到的 QQ 能不能进这支编队。能进返回空字符串。"""
    uin = str(uin or "").strip()
    if not uin.isdigit():
        return "扫到的 QQ 不对"
    lead_qq = str(lead_qq or "").strip()
    if not lead_qq:
        team, why = _team(team_id)
        if why:
            return why
        lead_qq = citydb.attack_qq_of(team["organizer_id"])
    if lead_qq and uin == lead_qq:
        return "扫到的是指挥者正在用的攻打 QQ，不能入队"
    for who in _team_qqs(team_id):
        if who["qq"] == uin:
            return "这个 QQ 已经在这支编队里"
    return ""


def join_after_scan(team_id, slot, user_id, uin) -> str:
    """扫码绑定之后加入编队。成功返回空字符串。"""
    _ensure()
    team, why = _team(team_id)
    if why:
        return why
    slot, why = _slot_no(slot)
    if why:
        return why
    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        return "没有这个账号"
    why = refuse_uin(team["id"], uin)
    if why:
        _set_slot(team["id"], slot, user_id, _STATE_WAIT, why)
        return why
    from . import desk
    who = desk._account_row(user_id)
    if not who or not who["qq"]:
        return "这个号还没绑定攻打 QQ"
    if who["region"] > 0 and not desk.same_region_group(who["region"], team["region"]):
        why = "不在同一组区服"
        _set_slot(team["id"], slot, user_id, _STATE_WAIT, why)
        return why
    if who["country"] and who["country"] != int(team["country_id"]):
        why = f"这个号的国家是{citydb.country_name(who['country']) or who['country']}"
        _set_slot(team["id"], slot, user_id, _STATE_WAIT, why)
        return why
    conn = citydb.connect()
    try:
        other = conn.execute(
            "SELECT team_id FROM war_member WHERE user_id=? AND team_id!=? "
            "AND IFNULL(status,'wait')!='out'",
            (user_id, team["id"])).fetchone()
        if other:
            why = "这个号已经在另一支编队里"
            _set_slot(team["id"], slot, user_id, _STATE_WAIT, why)
            return why
        here = conn.execute(
            "SELECT IFNULL(status,'wait') FROM war_member WHERE team_id=? AND user_id=?",
            (team["id"], user_id)).fetchone()
        if here:
            conn.execute(
                "UPDATE war_member SET accept=1, status='in' WHERE team_id=? AND user_id=?",
                (team["id"], user_id))
        else:
            conn.execute(
                "INSERT INTO war_member(team_id, user_id, accept, status) VALUES (?,?,1,'in')",
                (team["id"], user_id))
        conn.commit()
    finally:
        conn.close()
    citydb.clear_team_hits(team["id"])
    citydb.note_desk_text(f"已加入编队「{team['name']}」", user_id)
    desk.touch_team_op(team["id"])
    _set_slot(team["id"], slot, user_id, _STATE_IN, "")
    log.info("扫码名额 %s 的 QQ %s 已加入编队 %s", slot, uin, team["id"])
    return ""


def release_after_task(team_id) -> None:
    """任务结束后，只让这支编队扫码进来的号退出游戏登录。

    走现有的关闭攻打。这个 QQ 还绑着别的网站账号时，共用线程不会被强关。
    指挥者自己的号不动。
    """
    _ensure()
    try:
        team_id = int(team_id or 0)
    except (TypeError, ValueError):
        return
    if team_id <= 0:
        return
    lead_id = 0
    conn = citydb.connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT organizer_id FROM war_team WHERE id=?", (team_id,)).fetchone()
        if row:
            lead_id = int(row[0] or 0)
        guests = conn.execute(
            "SELECT user_id, state FROM war_qr_invite WHERE team_id=?",
            (team_id,)).fetchall()
    finally:
        conn.close()
    lead_qq = citydb.attack_qq_of(lead_id) if lead_id else ""
    for user_id, state in guests:
        user_id = int(user_id)
        if user_id == lead_id:
            continue
        qq = citydb.attack_qq_of(user_id)
        if lead_qq and qq and qq == lead_qq:
            log.info("扫码号 %s 的 QQ 是指挥者正在用的，不下线", citydb.username_of(user_id))
            continue
        citydb.clear_page_login(user_id)
        if not qq:
            continue
        why = citydb.close_attack_now(user_id)
        if why:
            log.info("扫码号 %s 任务结束下线没成：%s", citydb.username_of(user_id), why)
        elif state == _STATE_IN:
            citydb.note_desk_text("编队任务结束，扫码进来的号已退出游戏登录", user_id)


def forget_team(team_id) -> None:
    """解散编队时先让扫码号下线，再去掉名额记录。"""
    release_after_task(team_id)
    try:
        team_id = int(team_id or 0)
    except (TypeError, ValueError):
        return
    if team_id <= 0:
        return
    _ensure()
    conn = citydb.connect()
    try:
        conn.execute("DELETE FROM war_qr_invite WHERE team_id=?", (team_id,))
        conn.commit()
    finally:
        conn.close()


def _ensure() -> None:
    global _ready
    if _ready:
        return
    conn = citydb.connect()
    try:
        conn.execute(_STATE_HOLD)
        conn.commit()
    finally:
        conn.close()
    _ready = True


def _team(team_id):
    from . import desk
    try:
        team_id = int(team_id or 0)
    except (TypeError, ValueError):
        return None, "没有这支编队"
    team = desk._team_row(team_id)
    if not team:
        return None, "没有这支编队"
    return team, ""


def _slot_no(slot):
    try:
        slot = int(slot)
    except (TypeError, ValueError):
        return 0, "名额不对"
    if slot < 1 or slot > _INVITE_MAX:
        return 0, f"最多邀请 {_INVITE_MAX} 个账号"
    return slot, ""


def _slot_row(team_id, slot):
    conn = citydb.connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT user_id, state, IFNULL(note,'') FROM war_qr_invite "
            "WHERE team_id=? AND slot=?",
            (int(team_id), int(slot))).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    state = row[1] if row[1] in (_STATE_WAIT, _STATE_IN) else _STATE_WAIT
    return {"user_id": int(row[0]), "state": state, "note": str(row[2] or "")}


def _set_slot(team_id, slot, user_id, state, note) -> None:
    conn = citydb.connect()
    try:
        conn.execute(
            "INSERT INTO war_qr_invite(team_id, slot, user_id, state, note) "
            "VALUES (?,?,?,?,?) "
            "ON CONFLICT(team_id, slot) DO UPDATE SET "
            "user_id=excluded.user_id, state=excluded.state, note=excluded.note",
            (int(team_id), int(slot), int(user_id), state, str(note or "")))
        conn.commit()
    finally:
        conn.close()


def _guest_for(team_id, slot):
    row = _slot_row(team_id, slot)
    if row:
        return row["user_id"], ""
    name = f"qr{int(team_id)}n{int(slot)}"
    uid = citydb.user_id_by_name(name)
    if not uid:
        uid = citydb.create_user(
            name, secrets.token_urlsafe(_GUEST_PASS_LEN), "", _GUEST_TIER) or 0
    if not uid:
        return 0, "没能建扫码账号"
    _set_slot(team_id, slot, uid, _STATE_WAIT, "")
    return uid, ""


def _slot_view(team_id, slot) -> dict:
    row = _slot_row(team_id, slot)
    user_id = int(row["user_id"]) if row else 0
    qq = citydb.attack_qq_of(user_id) if user_id else ""
    path = citydb.page_login_path(user_id) if user_id else ""
    state = row["state"] if row else ""
    ready = bool(path and os.path.isfile(path) and state != _STATE_IN)
    note = row["note"] if row else ""
    if state == _STATE_IN:
        text = f"已加入 · QQ {qq}" if qq else "已加入"
    elif ready:
        text = "等待扫码"
    elif row:
        text = note or "正在出码"
    else:
        text = "空名额"
    stamp = ""
    if ready:
        try:
            stamp = str(int(os.path.getmtime(path)))
        except OSError:
            stamp = "1"
    return {
        "slot": slot,
        "user_id": user_id,
        "state": state,
        "qq": qq,
        "qr": ready,
        "qr_at": stamp,
        "note": note,
        "text": text,
    }


def _team_qqs(team_id) -> list:
    conn = citydb.connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT u.id, IFNULL(u.attack_qq,'') FROM war_member m "
            "JOIN app_user u ON u.id=m.user_id "
            "WHERE m.team_id=? AND IFNULL(m.status,'wait')!='out'",
            (int(team_id),)).fetchall()
    finally:
        conn.close()
    return [{"id": int(row[0]), "qq": str(row[1] or "").strip()} for row in rows]
