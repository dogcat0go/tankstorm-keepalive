# tankstorm-keepalive  Copyright (C) 2026 Dimlitter
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# 本程序是自由软件：你可以依据自由软件基金会发布的 GNU Affero 通用公共许可证
# （第 3 版，或你选择的任何更新版本）之条款，再分发和/或修改它。
# 本程序希望能有用，但不提供任何担保；甚至不含适销性或特定用途适用性的默示担保。
# 详见随附的 LICENSE 文件，或 <https://www.gnu.org/licenses/>。
"""编队攻打：每个号用自己的策略。被打回首都后补士气或行动力再继续，恢复卡用到这个号的上限就停。"""

from . import citydb

_CARD_DEFAULT = 100
_CARD_CAP_MAX = 999
_RETRY_PAD = 20


def card_cap(user_id) -> int:
    """这个号配置的最多恢复卡。清城下单读的也是 app_user.card_max。"""
    try:
        user_id = int(user_id or 0)
    except (TypeError, ValueError):
        return _CARD_DEFAULT
    if user_id <= 0:
        return _CARD_DEFAULT
    conn = citydb.connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT IFNULL(card_max,100) FROM app_user WHERE id=?",
            (user_id,)).fetchone()
    finally:
        conn.close()
    n = int(row[0]) if row and row[0] is not None else _CARD_DEFAULT
    if n < 0:
        return 0
    if n > _CARD_CAP_MAX:
        return _CARD_CAP_MAX
    return n


def defeated(why) -> bool:
    """自己被别人打败，一般是人回到了首都。"""
    text = str(why or "")
    return "被别人打败" in text or "回到首都" in text


def cards_spent(why) -> bool:
    """恢复卡额度用完，或者两种恢复卡都没有。"""
    text = str(why or "")
    if "恢复卡已用完" in text or "两种恢复卡都没有" in text:
        return True
    return "恢复卡" in text and "达到上限" in text


def with_cards(config, cards) -> dict:
    fight_config = dict(config or {})
    war = dict(fight_config.get("国战") or {})
    war["单次最多用几张恢复卡"] = int(cards)
    fight_config["国战"] = war
    return fight_config


def _country(rec, config, country_war) -> int:
    conf = (config or {}).get("国战") or {}
    try:
        country = int(conf.get("自己国家ID") or 0)
    except (TypeError, ValueError):
        country = 0
    if country <= 0:
        country = country_war._daily.read_my_country(rec) or 0
    return int(country or 0)


def recover(rec, sock, config, bag) -> str:
    """人在首都时按现有出城逻辑补士气；士气不够再开恢复卡。失败返回原因。"""
    from . import country_war

    held = citydb.fight_hold()
    if held:
        return held
    my = _country(rec, config, country_war)
    if not my:
        return "读不到自己的国家，不能补士气"
    _power, loc, _times, panel = country_war._panel(sock, rec, my)
    try:
        spot = int(loc or 0)
    except (TypeError, ValueError):
        spot = 0
    if not spot:
        return "读不到当前所在城市，不能补士气"
    morale = country_war._read_path(panel, country_war.F_MORALE) if isinstance(panel, dict) else None
    citydb.note_attack_here(spot, power=_power, morale=morale)
    if not country_war._is_capital(spot, my):
        return ""
    return country_war._ready_to_leave(sock, rec, config, spot, my, bag)


def _label(city) -> str:
    try:
        cid = int(city or 0)
    except (TypeError, ValueError):
        return ""
    name = citydb.city_name(cid) if cid else ""
    return f"{cid} {name}".strip()


def _cap_text(used, limit) -> str:
    return f"本次已用 {int(used)}/{int(limit)} 张恢复卡"


def _plan_text(plan) -> str:
    prefer = (plan or {}).get("prefer") or {}
    bits = []
    if prefer.get("officer"):
        bits.append("优先卫队")
    if prefer.get("vip"):
        bits.append("优先VIP")
    if prefer.get("only_officer"):
        bits.append("专门打官员/卫队")
    return "、".join(bits)


def run_clear(rec, sock, config, beater, city, uid="", again=False) -> None:
    """清城或打指定的人。被打回首都就补完再打，恢复卡不超过这个号的上限。

    again 为真时，这一次单人进攻跳过战败库拦截。打完或中途停下都清掉。
    """
    from . import socket_keepalive

    user_id = citydb.attack_context_user()
    uid = str(uid or "").strip()
    label = _label(city)
    if not citydb.attack_tier(citydb.user_tier(user_id)):
        citydb.note_desk_text("攻打需要中级或高级订阅" if uid else "清城需要中级或高级订阅")
        return
    limit = card_cap(user_id)
    used = 0
    bag = {"used": 0}
    rounds = 0
    max_rounds = limit + _RETRY_PAD
    while rounds < max_rounds:
        rounds += 1
        held = citydb.fight_hold()
        if held:
            citydb.note_desk_text(f"{label} {held}")
            return
        left = max(0, limit - used)
        if left <= 0 and used > 0:
            citydb.note_desk_text(f"{label} 恢复卡已到上限，{_cap_text(used, limit)}")
            return
        why = citydb.add_attack_order(user_id, city, uid, cards=left if limit else 0)
        if why:
            citydb.note_desk_text(f"{'攻打' if uid else '清城'} {label} 没排上：{why}")
            return
        job = citydb.claim_named_order(user_id, city, uid)
        if not job:
            citydb.note_desk_text(f"{label} 的{'攻打' if uid else '清城'}还在打")
            return
        citydb.note_desk_text(f"正在攻打 {label} 的 {uid}" if uid else f"正在清城 {label}")
        if again and uid:
            citydb.ignore_fail_once(uid)
        try:
            result = socket_keepalive._fight_claimed(
                rec, sock, with_cards(config, left if limit else 0), beater, job) or {}
        finally:
            citydb.clear_ignore_fail()
        used += int(result.get("cards") or 0)
        bag["used"] = used
        reason = str(result.get("why") or "")
        if reason in ("已暂停", "编队已暂停", "队员已暂停", "编队任务结束", "编队任务中"):
            citydb.note_desk_text(f"{label} {reason}")
            return
        if used >= limit and (defeated(reason) or cards_spent(reason) or "出不了首都" in reason):
            citydb.note_desk_text(f"{label} 恢复卡已到上限，{_cap_text(used, limit)}")
            return
        if not defeated(reason) and "出不了首都" not in reason:
            if rounds > 1:
                citydb.note_desk_text(f"{label} 补完士气或行动力后继续进攻，已打完")
            return
        citydb.note_desk_text(f"{label} 被打回首都，补士气或行动力后继续")
        held = citydb.fight_hold()
        if held:
            citydb.note_desk_text(f"{label} {held}")
            return
        fight_config = with_cards(config, limit)
        blocked = recover(rec, sock, fight_config, bag)
        used = int(bag.get("used") or used)
        if blocked:
            citydb.note_desk_text(f"{label} 补完仍不能出城：{blocked}")
            return
        if used >= limit:
            citydb.note_desk_text(f"{label} 恢复卡已到上限，{_cap_text(used, limit)}")
            return
    citydb.note_desk_text(f"{label} 恢复卡已到上限，{_cap_text(used, limit)}")


def run_attack(rec, sock, config, beater, city, country_war) -> None:
    """地图攻打一座城。和清城读同一套该号策略：优先卫队/VIP、专门打官员、
    士气低于时补士气或撤退。被打回首都就补完再走，恢复卡不超过这个号的上限。
    """
    user_id = citydb.attack_context_user()
    my = _country(rec, config, country_war)
    if not my:
        citydb.note_desk_text("读不到自己的国家，不能攻打")
        return
    owner = int((citydb.city_map().get(city) or {}).get("owner") or 0)
    label = _label(city)
    if owner == my:
        citydb.note_desk_text(f"{label} 是己方城市")
        return
    limit = card_cap(user_id)
    used = 0
    bag = {"used": 0}
    rounds = 0
    max_rounds = limit + _RETRY_PAD
    out = {}
    citydb.note_fight_busy(True)
    try:
        while rounds < max_rounds:
            rounds += 1
            held = citydb.fight_hold()
            if held:
                citydb.note_desk_text(f"攻打 {label} {held}")
                return
            left = max(0, limit - used)
            if left <= 0 and used > 0:
                citydb.note_desk_text(f"攻打 {label} 恢复卡已到上限，{_cap_text(used, limit)}")
                return
            fight_config = with_cards(config, left if limit else 0)
            from . import desk
            country_war.guard_low_morale(sock, rec, fight_config)
            plan = citydb.clear_fight_plan(user_id)
            hint = _plan_text(plan)
            citydb.note_desk_text(f"正在攻打 {label}" + (f"，{hint}" if hint else ""))
            with desk._lane():
                out = country_war.walk_to(
                    rec, sock, fight_config, city, beat=beater,
                    enter_target=True, max_steps=desk._ATTACK_STEPS,
                    move_cards=bag, clear_plan=plan)
            used = max(used, int(bag.get("used") or 0), int((out or {}).get("用卡") or 0))
            bag["used"] = used
            why = str((out or {}).get("停止原因") or "").strip()
            landed = int((out or {}).get("走到") or 0)
            if landed > 0:
                citydb.note_attack_here(landed)
            if used >= limit and (defeated(why) or cards_spent(why) or "出不了首都" in why):
                citydb.note_desk_text(f"攻打 {label} 恢复卡已到上限，{_cap_text(used, limit)}")
                return
            if not defeated(why) and "出不了首都" not in why:
                tail = f"，{hint}" if hint else ""
                if rounds > 1 and not why and landed == city:
                    citydb.note_desk_text(f"攻打 {label} 补完士气或行动力后继续，已攻到{tail}")
                elif why:
                    citydb.note_desk_text(f"攻打 {label} 时停下：{why}{tail}")
                elif landed == city:
                    citydb.note_desk_text(f"已攻到 {label}{tail}")
                else:
                    citydb.note_desk_text(
                        f"朝 {label} 走了，停在 {_label(landed)}。这一次最多走进 {desk._ATTACK_STEPS} 座城{tail}")
                return
            citydb.note_desk_text(f"攻打 {label} 被打回首都，补士气或行动力后继续")
            held = citydb.fight_hold()
            if held:
                citydb.note_desk_text(f"攻打 {label} {held}")
                return
            blocked = recover(rec, sock, with_cards(config, limit), bag)
            used = max(used, int(bag.get("used") or 0))
            if blocked:
                citydb.note_desk_text(f"攻打 {label} 补完仍不能出城：{blocked}")
                return
            if used >= limit:
                citydb.note_desk_text(f"攻打 {label} 恢复卡已到上限，{_cap_text(used, limit)}")
                return
        citydb.note_desk_text(f"攻打 {label} 恢复卡已到上限，{_cap_text(used, limit)}")
    finally:
        citydb.note_fight_busy(False)
