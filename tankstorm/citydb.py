# tankstorm-keepalive  Copyright (C) 2026 Dimlitter
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# 本程序是自由软件：你可以依据自由软件基金会发布的 GNU Affero 通用公共许可证
# （第 3 版，或你选择的任何更新版本）之条款，再分发和/或修改它。
# 本程序希望能有用，但不提供任何担保；甚至不含适销性或特定用途适用性的默示担保。
# 详见随附的 LICENSE 文件，或 <https://www.gnu.org/licenses/>。
"""城市玩家 SQLite：目录表来自游戏 CDN 的 CityData / CountryName，玩家表由
`--city-players` 翻页写入。库文件在程序目录 `city_players.db`。
"""

import json
import os
import re
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from .log import get_logger
from .paths import user_path
from .wargame_battle import clean as _clean_wargame_battle

log = get_logger()

DB_FILE = user_path("city_players.db")
CLEAR_PRIO_PAGE_FROM = 1  # 优先攻打扫页默认从第 1 页起，页码从 1 起算
CLEAR_PRIO_PAGE_TO = 5    # 优先攻打默认先扫前 5 页

# 文件名带版本日期，游戏改版后从 config_*.xml 的 countryCity / countryName 更新。
_CDN = "https://redwar-cdn.sincetimes.com/100616028/res/20120522/config/"
CITY_DAT = _CDN + "CityData_2019091902.dat"
COUNTRY_DAT = _CDN + "CountryName_2018122001.dat"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS country (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS city (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    country_id  INTEGER,
    city_level  INTEGER,
    city_type   INTEGER
);
CREATE TABLE IF NOT EXISTS player (
    uid               TEXT NOT NULL,
    city_id           INTEGER NOT NULL,
    name              TEXT,
    lvl               INTEGER,
    morale            INTEGER,
    combat_power      INTEGER,
    country_id        INTEGER,
    vip_type          INTEGER,
    vip_level         INTEGER,
    officer_position  INTEGER,
    league_point      INTEGER,
    league_title      INTEGER,
    pic               TEXT,
    fetched_at        TEXT NOT NULL,
    page              INTEGER,
    absent            INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (uid, city_id)
);
CREATE INDEX IF NOT EXISTS player_city ON player(city_id);
CREATE TABLE IF NOT EXISTS atk_fail (
    acct     TEXT NOT NULL DEFAULT '',
    uid      TEXT NOT NULL,
    name     TEXT,
    city_id  INTEGER,
    ret      INTEGER,
    reason   TEXT,
    at       TEXT NOT NULL,
    PRIMARY KEY (acct, uid)
);
CREATE TABLE IF NOT EXISTS city_occupy (
    city_id         INTEGER PRIMARY KEY,
    occupy_country  INTEGER,
    user_cnt        INTEGER,
    fetched_at      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS app_user (
    id              INTEGER PRIMARY KEY,
    username        TEXT UNIQUE NOT NULL,
    password_hash   TEXT NOT NULL,
    feishu_webhook  TEXT,
    qq_api          TEXT,
    qq_token        TEXT,
    qq_target       TEXT,
    expires_at      TEXT,
    tier            TEXT NOT NULL DEFAULT '初级',
    admin           INTEGER NOT NULL DEFAULT 0,
    auto_lock       INTEGER NOT NULL DEFAULT 0,
    watch_on        INTEGER NOT NULL DEFAULT 0,
    soul_token_on   INTEGER NOT NULL DEFAULT 0,
    hold_min        INTEGER NOT NULL DEFAULT 0,
    hold_all        INTEGER NOT NULL DEFAULT 1,
    card_max        INTEGER NOT NULL DEFAULT 100,
    retreat_mode    TEXT NOT NULL DEFAULT 'hops',
    retreat_hops    INTEGER NOT NULL DEFAULT 3,
    retreat_city    INTEGER NOT NULL DEFAULT 0,
    retreat_fail    INTEGER NOT NULL DEFAULT 0,
    lock_cards      INTEGER NOT NULL DEFAULT 3,
    clear_mode      TEXT NOT NULL DEFAULT 'head',
    clear_from      INTEGER NOT NULL DEFAULT 1,
    clear_to        INTEGER NOT NULL DEFAULT 5,
    clear_wait      INTEGER NOT NULL DEFAULT 0,
    clear_scan      INTEGER NOT NULL DEFAULT 0,
    clear_retreat_mode TEXT NOT NULL DEFAULT 'off',
    clear_retreat_hops INTEGER NOT NULL DEFAULT 3,
    clear_retreat_city INTEGER NOT NULL DEFAULT 0,
    clear_retreat_fail INTEGER NOT NULL DEFAULT 0,
    modo_cards      INTEGER NOT NULL DEFAULT 0,
    away_morale     INTEGER NOT NULL DEFAULT 100,
    ap_card_line    INTEGER NOT NULL DEFAULT 500,
    clear_prio_vip  INTEGER NOT NULL DEFAULT 0,
    clear_prio_officer INTEGER NOT NULL DEFAULT 0,
    clear_officer_only INTEGER NOT NULL DEFAULT 0,
    daily_switch    TEXT,
    daily_at        TEXT NOT NULL DEFAULT '',
    daily_last      TEXT NOT NULL DEFAULT '',
    modo_at         TEXT NOT NULL DEFAULT '',
    modo_last       TEXT NOT NULL DEFAULT '',
    off_at          TEXT NOT NULL DEFAULT '',
    region          INTEGER NOT NULL DEFAULT 0,
    game_country    INTEGER NOT NULL DEFAULT 0,
    storm_cap       INTEGER,
    storm_used      INTEGER NOT NULL DEFAULT 0,
    storm_day       TEXT NOT NULL DEFAULT '',
    open_cards      TEXT NOT NULL DEFAULT '',
    clean_items     TEXT NOT NULL DEFAULT '',
    drop_items      TEXT NOT NULL DEFAULT '',
    guide_seen      TEXT NOT NULL DEFAULT '',
    desk_test       INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS scan_plan (
    id           INTEGER PRIMARY KEY CHECK (id = 1),
    gap_sec      INTEGER NOT NULL,
    quiet_start  TEXT NOT NULL DEFAULT '',
    quiet_end    TEXT NOT NULL DEFAULT '',
    ranges_json  TEXT NOT NULL DEFAULT '[]',
    updated_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS atk_order (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL,
    city_id     INTEGER NOT NULL,
    uid         TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL,
    reason      TEXT,
    auto        INTEGER NOT NULL DEFAULT 0,
    beats       INTEGER,
    card_max    INTEGER,
    run_at      TEXT,
    kind        TEXT NOT NULL DEFAULT '',
    name        TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS daily_job (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL,
    kind        TEXT NOT NULL,
    params      TEXT NOT NULL DEFAULT '{}',
    status      TEXT NOT NULL,
    detail      TEXT NOT NULL DEFAULT '',
    ready_at    TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS atk_signal (
    name  TEXT PRIMARY KEY,
    value TEXT,
    at    TEXT
);
CREATE TABLE IF NOT EXISTS lock_card_use (
    id       INTEGER PRIMARY KEY,
    user_id  INTEGER NOT NULL,
    at       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS storm_reject (
    id       INTEGER PRIMARY KEY,
    user_id  INTEGER NOT NULL,
    name     TEXT NOT NULL,
    at       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS clear_prio (
    user_id  INTEGER NOT NULL,
    uid      TEXT NOT NULL,
    rank     INTEGER NOT NULL,
    seq      INTEGER NOT NULL,
    PRIMARY KEY (user_id, uid)
);
CREATE TABLE IF NOT EXISTS app_session (
    token      TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS app_login (
    id      INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    at      TEXT NOT NULL,
    ip      TEXT NOT NULL,
    device  TEXT NOT NULL,
    agent   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS app_clock (
    user_id    INTEGER PRIMARY KEY,
    delta_ms   INTEGER NOT NULL,
    mono_ms    INTEGER NOT NULL,
    seen_ms    INTEGER NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS watch_sub (
    user_id      INTEGER NOT NULL,
    city_id      INTEGER NOT NULL,
    uid          TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    last_present INTEGER,
    lock_sent    INTEGER NOT NULL DEFAULT 0,
    name         TEXT NOT NULL DEFAULT '',
    lock_skip    INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, city_id, uid)
);
CREATE TABLE IF NOT EXISTS wargame_brief (
    self_uid    TEXT NOT NULL,
    enemy_uid   TEXT NOT NULL,
    enemy_name  TEXT NOT NULL DEFAULT '',
    battle      TEXT NOT NULL,
    at          TEXT NOT NULL,
    PRIMARY KEY (self_uid, enemy_uid)
);
CREATE TABLE IF NOT EXISTS wargame_recent (
    id          INTEGER PRIMARY KEY,
    self_uid    TEXT NOT NULL,
    enemy_uid   TEXT NOT NULL,
    enemy_name  TEXT NOT NULL DEFAULT '',
    battle      TEXT NOT NULL,
    at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS wargame_recent_pair
    ON wargame_recent(self_uid, enemy_uid, id);
CREATE TABLE IF NOT EXISTS war_team (
    id           INTEGER PRIMARY KEY,
    region       INTEGER NOT NULL,
    country_id   INTEGER NOT NULL,
    organizer_id INTEGER NOT NULL,
    name         TEXT NOT NULL DEFAULT '国战编队',
    task         TEXT NOT NULL DEFAULT 'idle',
    created_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS war_member (
    team_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    accept  INTEGER NOT NULL DEFAULT 0,
    status  TEXT NOT NULL DEFAULT 'wait',
    held    INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (team_id, user_id)
);
"""


_schema_ready = False

# Windows 上 sqlite3.connect 的 timeout 拦不住文件锁，会在任务线程里卡死。
# 写库放到单独线程，打人线程最多等一秒。这一次写入仍会做完再关连接，
# 不能中途杀掉，否则库头会指向还没落盘的页。
DB_OP_TIMEOUT = 1.0
_db_lock = threading.Lock()


def _run_timeout(fn, timeout=DB_OP_TIMEOUT, default=None):
    box = [default]
    done = threading.Event()

    def run():
        try:
            with _db_lock:
                box[0] = fn()
        except Exception as exc:
            box[0] = exc
        finally:
            done.set()

    # 非守护线程：进程正常退出时会等它提交并关闭，不会把 WAL 写一半掐掉。
    threading.Thread(target=run, daemon=False).start()
    if not done.wait(timeout):
        log.info("sqlite 超过 %.0f 秒还没完，打人先继续，这次写入仍会做完", timeout)
        return default
    if isinstance(box[0], Exception):
        log.info("sqlite 失败，跳过：%s", box[0])
        return default
    return box[0]


def _park_bad_db():
    """库文件坏了就改名留着，下次打开时按空库重建。"""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    moved = False
    for suffix in ("", "-wal", "-shm"):
        src = DB_FILE + suffix
        if not os.path.exists(src):
            continue
        os.replace(src, f"{DB_FILE}.bad-{stamp}{suffix}")
        moved = True
    if moved:
        log.error("城市库已损坏，原文件已改名留在旁边，重新建一个空库")


# 仓库里提交过的三份 wal。末帧提交页数分别是 391、381、382。
# 盐对得上时，SQLite 会按这个页数截短主库，Datasette 报 database disk image is malformed。
_POISON_WAL = {
    (8272, 0x21506018, 0x222353DB, 391),
    (8272, 0x0FDE2027, 0xF315CFB1, 381),
    (1948792, 0x321786B9, 0x78888D51, 382),
}


def sideline_poison_wal():
    """挪走会把主库截短的 wal。

    末帧的盐必须和文件头一致，提交页数还得小于主库文件头里的页数。
    正在用的 wal 提交页数不会比主库小，不会动。帧数对不齐（写到一半）也不动。
    上面三份已提交的快照按大小和盐认，主库已经被截短也一样挪走。
    """
    wal = DB_FILE + "-wal"
    try:
        if not os.path.isfile(wal):
            return False
        size = os.path.getsize(wal)
        with open(wal, "rb") as f:
            hdr = f.read(32)
            if len(hdr) < 32 or hdr[:4] not in (b"\x37\x7f\x06\x82", b"\x37\x7f\x06\x83"):
                return False
            page = int.from_bytes(hdr[8:12], "big")
            if page < 512 or page > 65536 or page & (page - 1):
                return False
            frame = 24 + page
            if size < 32 + frame or (size - 32) % frame:
                return False
            f.seek(size - frame)
            last = f.read(24)
        if len(last) != 24 or last[8:16] != hdr[16:24]:
            return False
        salt1 = int.from_bytes(hdr[16:20], "big")
        salt2 = int.from_bytes(hdr[20:24], "big")
        dbsize = int.from_bytes(last[4:8], "big")
        poison = (size, salt1, salt2, dbsize) in _POISON_WAL
        if not poison and dbsize:
            with open(DB_FILE, "rb") as f:
                dbh = f.read(100)
            if dbh.startswith(b"SQLite format 3\x00") and len(dbh) >= 32:
                pages = int.from_bytes(dbh[28:32], "big")
                poison = pages > dbsize
        if not poison:
            return False
        stamp = datetime.now().strftime("%Y%m%d%H%M%S")
        for suf in ("-wal", "-shm"):
            src = DB_FILE + suf
            if not os.path.isfile(src):
                continue
            dest = src + ".stale-" + stamp
            os.replace(src, dest)
            log.info("已挪走会截断主库的旧文件 %s", os.path.basename(dest))
        return True
    except OSError as exc:
        log.info("检查旧 wal 失败，继续打开：%s", exc)
        return False


_attack_wake = None
_wal_checked = False
_wal_lock = threading.Lock()


def bind_attack_wake(fn) -> None:
    """有新订单、指挥或页面请求时叫醒对应的攻打线程。由保活进程挂上。"""
    global _attack_wake
    _attack_wake = fn


def poke_attack(user_id=0, uin="") -> None:
    fn = _attack_wake
    if fn is None:
        return
    try:
        fn(int(user_id or 0), str(uin or ""))
    except Exception:
        log.debug("叫醒攻打线程没成", exc_info=True)


def connect(readonly=False, timeout=15):
    """打开库。只读不改 journal，避免 DB Browser 开着时 PRAGMA 抢锁失败。

    建表/改列只做一次。每次 connect 都 PRAGMA journal_mode 的话，
    DB Browser 占着写锁会连等三次，国战心跳就被拖死。
    会截断主库的旧 wal 一个进程只认一次。挂机线程每秒打开几十次库，
    每次都读 wal 和主库文件头，CPU 就耗在这里。
    """
    global _schema_ready, _wal_checked
    if not _wal_checked:
        with _wal_lock:
            if not _wal_checked:
                sideline_poison_wal()
                _wal_checked = True
    if not _schema_ready:
        try:
            setup = sqlite3.connect(DB_FILE, timeout=timeout)
        except sqlite3.DatabaseError as exc:
            if "malformed" in str(exc).lower():
                log.error(
                    "打不开 %s：database disk image is malformed。"
                    "旧的 city_players.db-wal 已经把主库截断。"
                    "先停掉本程序和 Datasette；wal、shm 挪走后若仍打不开，"
                    "用备份恢复主库，或用带 sqlite_dbpage 的 sqlite3 执行 .recover。",
                    DB_FILE)
            raise
        try:
            setup.execute("PRAGMA journal_mode=WAL")
        except sqlite3.DatabaseError:
            setup.close()
            _park_bad_db()
            setup = sqlite3.connect(DB_FILE, timeout=timeout)
            setup.execute("PRAGMA journal_mode=WAL")
        try:
            setup.executescript(_SCHEMA)
            cols = {r[1] for r in setup.execute("PRAGMA table_info(player)")}
            if "page" not in cols:
                setup.execute("ALTER TABLE player ADD COLUMN page INTEGER")
                setup.commit()
            if cols and "absent" not in cols:
                setup.execute(
                    "ALTER TABLE player ADD COLUMN absent INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            ccols = {r[1] for r in setup.execute("PRAGMA table_info(city)")}
            if "near_city" not in ccols:
                setup.execute("ALTER TABLE city ADD COLUMN near_city TEXT")
                setup.commit()
            wcols = {r[1] for r in setup.execute("PRAGMA table_info(watch_sub)")}
            if wcols and "user_id" not in wcols:
                setup.execute("DROP TABLE watch_sub")
                setup.executescript(_SCHEMA)
                setup.commit()
                wcols = {r[1] for r in setup.execute("PRAGMA table_info(watch_sub)")}
            if wcols and "lock_sent" not in wcols:
                setup.execute(
                    "ALTER TABLE watch_sub ADD COLUMN lock_sent INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if wcols and "lock_skip" not in wcols:
                setup.execute(
                    "ALTER TABLE watch_sub ADD COLUMN lock_skip INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if wcols and "name" not in wcols:
                setup.execute(
                    "ALTER TABLE watch_sub ADD COLUMN name TEXT NOT NULL DEFAULT ''")
                setup.execute(
                    "UPDATE watch_sub SET name=("
                    " SELECT p.name FROM player p"
                    " WHERE p.uid=watch_sub.uid AND TRIM(IFNULL(p.name,''))!=''"
                    " ORDER BY p.fetched_at DESC LIMIT 1"
                    ") WHERE TRIM(IFNULL(name,''))='' AND EXISTS ("
                    " SELECT 1 FROM player p"
                    " WHERE p.uid=watch_sub.uid AND TRIM(IFNULL(p.name,''))!=''"
                    ")")
                setup.execute(
                    "UPDATE watch_sub SET name=("
                    " SELECT f.name FROM atk_fail f"
                    " WHERE f.uid=watch_sub.uid AND TRIM(IFNULL(f.name,''))!=''"
                    " ORDER BY f.at DESC LIMIT 1"
                    ") WHERE TRIM(IFNULL(name,''))='' AND EXISTS ("
                    " SELECT 1 FROM atk_fail f"
                    " WHERE f.uid=watch_sub.uid AND TRIM(IFNULL(f.name,''))!=''"
                    ")")
                setup.commit()
            ucols = {r[1] for r in setup.execute("PRAGMA table_info(app_user)")}
            if ucols and "expires_at" not in ucols:
                setup.execute("ALTER TABLE app_user ADD COLUMN expires_at TEXT")
                setup.commit()
            if ucols and "tier" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN tier TEXT NOT NULL DEFAULT '初级'")
                setup.commit()
            if ucols and "admin" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN admin INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ucols and "auto_lock" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN auto_lock INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ucols and "watch_on" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN watch_on INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ucols and "soul_token_on" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN soul_token_on INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ucols and "hold_min" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN hold_min INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ucols and "hold_all" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN hold_all INTEGER NOT NULL DEFAULT 1")
                setup.commit()
            marked = setup.execute(
                "SELECT 1 FROM atk_signal WHERE name='migrated:hold-all-default'"
            ).fetchone()
            if not marked:
                setup.execute("UPDATE app_user SET hold_all=1")
                setup.execute(
                    "INSERT INTO atk_signal(name, value, at) VALUES ('migrated:hold-all-default','1',?)",
                    (now_ts(),))
                setup.commit()
            if ucols and "card_max" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN card_max INTEGER NOT NULL DEFAULT 100")
                setup.commit()
            if ucols and "retreat_mode" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN retreat_mode TEXT NOT NULL DEFAULT 'hops'")
                setup.commit()
            if ucols and "retreat_hops" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN retreat_hops INTEGER NOT NULL DEFAULT 3")
                setup.commit()
            if ucols and "retreat_city" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN retreat_city INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ucols and "retreat_fail" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN retreat_fail INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ucols and "lock_cards" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN lock_cards INTEGER NOT NULL DEFAULT 3")
                setup.commit()
            if ucols and "clear_mode" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN clear_mode TEXT NOT NULL DEFAULT 'head'")
                setup.commit()
            if ucols and "clear_from" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN clear_from INTEGER NOT NULL DEFAULT 1")
                setup.commit()
            if ucols and "clear_to" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN clear_to INTEGER NOT NULL DEFAULT 5")
                setup.commit()
            if ucols and "clear_wait" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN clear_wait INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ucols and "clear_scan" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN clear_scan INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ucols and "clear_retreat_mode" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN clear_retreat_mode TEXT NOT NULL DEFAULT 'off'")
                setup.commit()
            if ucols and "clear_retreat_hops" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN clear_retreat_hops INTEGER NOT NULL DEFAULT 3")
                setup.commit()
            if ucols and "clear_retreat_city" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN clear_retreat_city INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ucols and "clear_retreat_fail" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN clear_retreat_fail INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ucols and "modo_cards" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN modo_cards INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ucols and "away_morale" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN away_morale INTEGER NOT NULL DEFAULT 100")
                setup.commit()
            if ucols and "ap_card_line" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN ap_card_line INTEGER NOT NULL DEFAULT 500")
                setup.commit()
            if ucols and "clear_prio_vip" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN clear_prio_vip INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ucols and "clear_prio_officer" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN clear_prio_officer INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ucols and "clear_officer_only" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN clear_officer_only INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ucols and "attack_acct" not in ucols:
                setup.execute("ALTER TABLE app_user ADD COLUMN attack_acct TEXT")
                setup.commit()
            if ucols and "attack_qq" not in ucols:
                setup.execute("ALTER TABLE app_user ADD COLUMN attack_qq TEXT")
                setup.commit()
            if ucols and "attack_qq_block" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN attack_qq_block INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ucols and "daily_switch" not in ucols:
                setup.execute("ALTER TABLE app_user ADD COLUMN daily_switch TEXT")
                setup.commit()
            if ucols and "daily_at" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN daily_at TEXT NOT NULL DEFAULT ''")
                setup.commit()
            if ucols and "daily_last" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN daily_last TEXT NOT NULL DEFAULT ''")
                setup.commit()
            if ucols and "modo_at" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN modo_at TEXT NOT NULL DEFAULT ''")
                setup.commit()
            if ucols and "modo_last" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN modo_last TEXT NOT NULL DEFAULT ''")
                setup.commit()
            if ucols and "off_at" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN off_at TEXT NOT NULL DEFAULT ''")
                setup.commit()
            if ucols and "region" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN region INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ucols and "game_country" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN game_country INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ucols and "storm_cap" not in ucols:
                setup.execute("ALTER TABLE app_user ADD COLUMN storm_cap INTEGER")
                setup.commit()
            if ucols and "storm_used" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN storm_used INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ucols and "storm_day" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN storm_day TEXT NOT NULL DEFAULT ''")
                day = beijing_day()
                start = beijing_now().replace(
                    hour=0, minute=0, second=0, microsecond=0)
                start_utc = start.astimezone(timezone.utc).strftime(
                    "%Y-%m-%dT%H:%M:%SZ")
                setup.execute("UPDATE app_user SET storm_used=0, storm_day=''")
                setup.execute(
                    "UPDATE app_user SET storm_used=("
                    " SELECT COUNT(*) FROM storm_reject"
                    " WHERE storm_reject.user_id=app_user.id AND at>=?"
                    "), storm_day=? "
                    "WHERE id IN (SELECT user_id FROM storm_reject WHERE at>=?)",
                    (start_utc, day, start_utc))
                setup.commit()
            if ucols and "open_cards" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN open_cards TEXT NOT NULL DEFAULT ''")
                setup.commit()
            if ucols and "clean_items" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN clean_items TEXT NOT NULL DEFAULT ''")
                setup.commit()
            if ucols and "drop_items" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN drop_items TEXT NOT NULL DEFAULT ''")
                setup.commit()
            if ucols and "guide_seen" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN guide_seen TEXT NOT NULL DEFAULT ''")
                setup.commit()
            if ucols and "desk_test" not in ucols:
                setup.execute(
                    "ALTER TABLE app_user ADD COLUMN desk_test INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            setup.execute("DROP TABLE IF EXISTS desk_hit")
            setup.commit()
            mcols = {r[1] for r in setup.execute("PRAGMA table_info(war_member)")}
            if mcols and "accept" not in mcols:
                setup.execute(
                    "ALTER TABLE war_member ADD COLUMN accept INTEGER NOT NULL DEFAULT 0")
                setup.execute(
                    "UPDATE war_member SET accept=1 WHERE user_id=("
                    " SELECT organizer_id FROM war_team"
                    " WHERE war_team.id=war_member.team_id)")
                setup.commit()
                mcols.add("accept")
            if mcols and "status" not in mcols:
                setup.execute(
                    "ALTER TABLE war_member ADD COLUMN status TEXT NOT NULL DEFAULT 'wait'")
                setup.execute(
                    "UPDATE war_member SET status='in' WHERE accept=1")
                setup.commit()
                mcols.add("status")
            if mcols and "held" not in mcols:
                setup.execute(
                    "ALTER TABLE war_member ADD COLUMN held INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            tcols = {r[1] for r in setup.execute("PRAGMA table_info(war_team)")}
            if tcols and "name" not in tcols:
                setup.execute(
                    "ALTER TABLE war_team ADD COLUMN name TEXT NOT NULL DEFAULT '国战编队'")
                setup.commit()
                tcols.add("name")
            if tcols and "task" not in tcols:
                setup.execute(
                    "ALTER TABLE war_team ADD COLUMN task TEXT NOT NULL DEFAULT 'idle'")
                setup.commit()
                tcols.add("task")
            if tcols and "last_op_at" not in tcols:
                setup.execute(
                    "ALTER TABLE war_team ADD COLUMN last_op_at TEXT NOT NULL DEFAULT ''")
                setup.commit()
            _fix_region_face(setup)
            _forget_page_names(setup)
            _ensure_attack_qq_map(setup)
            ocols = {r[1] for r in setup.execute("PRAGMA table_info(atk_order)")}
            if ocols and "uid" not in ocols:
                setup.execute(
                    "ALTER TABLE atk_order ADD COLUMN uid TEXT NOT NULL DEFAULT ''")
                setup.commit()
            if ocols and "auto" not in ocols:
                setup.execute(
                    "ALTER TABLE atk_order ADD COLUMN auto INTEGER NOT NULL DEFAULT 0")
                setup.commit()
            if ocols and "beats" not in ocols:
                setup.execute("ALTER TABLE atk_order ADD COLUMN beats INTEGER")
                setup.commit()
            if ocols and "card_max" not in ocols:
                setup.execute("ALTER TABLE atk_order ADD COLUMN card_max INTEGER")
                setup.commit()
            if ocols and "run_at" not in ocols:
                setup.execute("ALTER TABLE atk_order ADD COLUMN run_at TEXT")
                setup.commit()
            if ocols and "kind" not in ocols:
                setup.execute(
                    "ALTER TABLE atk_order ADD COLUMN kind TEXT NOT NULL DEFAULT ''")
                setup.commit()
            if ocols and "name" not in ocols:
                setup.execute(
                    "ALTER TABLE atk_order ADD COLUMN name TEXT NOT NULL DEFAULT ''")
                setup.execute(
                    "UPDATE atk_order SET name=("
                    " SELECT p.name FROM player p"
                    " WHERE p.uid=atk_order.uid AND p.city_id=atk_order.city_id"
                    " AND TRIM(IFNULL(p.name,''))!='' LIMIT 1"
                    ") WHERE TRIM(IFNULL(name,''))='' AND TRIM(IFNULL(uid,''))!=''"
                    " AND EXISTS ("
                    " SELECT 1 FROM player p WHERE p.uid=atk_order.uid"
                    " AND p.city_id=atk_order.city_id AND TRIM(IFNULL(p.name,''))!=''"
                    ")")
                setup.execute(
                    "UPDATE atk_order SET name=("
                    " SELECT p.name FROM player p"
                    " WHERE p.uid=atk_order.uid AND TRIM(IFNULL(p.name,''))!=''"
                    " ORDER BY p.fetched_at DESC LIMIT 1"
                    ") WHERE TRIM(IFNULL(name,''))='' AND TRIM(IFNULL(uid,''))!=''"
                    " AND EXISTS ("
                    " SELECT 1 FROM player p WHERE p.uid=atk_order.uid"
                    " AND TRIM(IFNULL(p.name,''))!=''"
                    ")")
                setup.execute(
                    "UPDATE atk_order SET name=("
                    " SELECT f.name FROM atk_fail f"
                    " WHERE f.uid=atk_order.uid AND TRIM(IFNULL(f.name,''))!=''"
                    " ORDER BY f.at DESC LIMIT 1"
                    ") WHERE TRIM(IFNULL(name,''))='' AND TRIM(IFNULL(uid,''))!=''"
                    " AND EXISTS ("
                    " SELECT 1 FROM atk_fail f WHERE f.uid=atk_order.uid"
                    " AND TRIM(IFNULL(f.name,''))!=''"
                    ")")
                setup.commit()
            fcols = {r[1] for r in setup.execute("PRAGMA table_info(atk_fail)")}
            if fcols and "acct" not in fcols:
                setup.execute(
                    "CREATE TABLE atk_fail_new ("
                    "acct TEXT NOT NULL DEFAULT '', uid TEXT NOT NULL, name TEXT, "
                    "city_id INTEGER, ret INTEGER, reason TEXT, at TEXT NOT NULL, "
                    "PRIMARY KEY (acct, uid))")
                setup.execute(
                    "INSERT INTO atk_fail_new(acct, uid, name, city_id, ret, reason, at) "
                    "SELECT '', uid, name, city_id, ret, reason, at FROM atk_fail")
                setup.execute("DROP TABLE atk_fail")
                setup.execute("ALTER TABLE atk_fail_new RENAME TO atk_fail")
                setup.commit()
            _assign_legacy_fails(setup)
            setup.commit()
            jcols = {r[1] for r in setup.execute("PRAGMA table_info(daily_job)")}
            if jcols and "ready_at" not in jcols:
                setup.execute(
                    "ALTER TABLE daily_job ADD COLUMN ready_at TEXT NOT NULL DEFAULT ''")
                setup.commit()
            _schema_ready = True
        except sqlite3.DatabaseError as exc:
            text = str(exc).lower()
            if "malformed" in text or "not a database" in text:
                log.error(
                    "打不开 %s：%s。"
                    "旧的 city_players.db-wal 可能已经把主库截断。"
                    "先停掉本程序和 Datasette；wal、shm 挪走后若仍打不开，"
                    "用备份恢复主库，或用带 sqlite_dbpage 的 sqlite3 执行 .recover。",
                    DB_FILE, exc)
            raise
        finally:
            setup.close()
    # URI mode=ro 建不了 WAL 的共享内存文件。Windows 上会间歇报 disk I/O error，
    # 挂机线程读库一失败就把游戏连接掐掉。query_only 只禁写，仍然能打开 -shm。
    if readonly:
        conn = sqlite3.connect(DB_FILE, timeout=timeout)
        conn.execute("PRAGMA query_only=ON")
        return conn
    return sqlite3.connect(DB_FILE, timeout=timeout)


def _gbk_tsv(url: str) -> list:
    r = requests.get(url, timeout=20)
    r.raise_for_status()
    lines = r.content.decode("gbk").splitlines()
    rows = []
    for line in lines[2:]:          # 第 0 行类型，第 1 行中文列名
        if not line.strip():
            continue
        rows.append(line.split("\t"))
    return rows


def _parse_near(s):
    out = []
    for x in str(s or "").replace('"', "").split(","):
        x = x.strip()
        if x.isdigit():
            out.append(int(x))
    return out


def ensure_catalog(force: bool = False) -> int:
    """把官方城市表灌进 sqlite。已有数据且不 force 就跳过下载。返回城市数。"""
    conn = connect()
    try:
        n = conn.execute("SELECT COUNT(*) FROM city").fetchone()[0]
        near_n = conn.execute(
            "SELECT COUNT(*) FROM city WHERE IFNULL(near_city,'')!=''"
        ).fetchone()[0]
        if n and near_n and not force:
            return n
        cities = _gbk_tsv(CITY_DAT)
        countries = _gbk_tsv(COUNTRY_DAT)
        conn.executemany(
            "INSERT OR REPLACE INTO country(id, name) VALUES (?,?)",
            [(int(c[0]), c[1]) for c in countries if c[0].isdigit()])
        rows = []
        for c in cities:
            if not c[0].isdigit():
                continue
            near = ",".join(str(x) for x in _parse_near(c[10] if len(c) > 10 else ""))
            rows.append((int(c[0]), c[1],
                         int(c[2]) if len(c) > 2 and c[2].isdigit() else None,
                         int(c[3]) if len(c) > 3 and c[3].isdigit() else None,
                         int(c[6]) if len(c) > 6 and c[6].isdigit() else None,
                         near or None))
        conn.executemany(
            "INSERT OR REPLACE INTO city(id, name, country_id, city_level, city_type, near_city) "
            "VALUES (?,?,?,?,?,?)", rows)
        conn.commit()
        log.info("已写入城市目录 %d 座、阵营 %d 个 → %s",
                 len(rows), len(countries), DB_FILE)
        return len(rows)
    finally:
        conn.close()


def city_name(city_id: int, conn=None) -> str:
    own = conn is None
    if own:
        conn = connect()
    try:
        row = conn.execute("SELECT name FROM city WHERE id=?", (int(city_id),)).fetchone()
        return row[0] if row else ""
    finally:
        if own:
            conn.close()


def city_id_named(name: str) -> int:
    """按城名找目录里的 id。同名取最小的那个。没有这座城返回 0。"""
    text = str(name or "").strip()
    if not text:
        return 0
    ensure_catalog()
    conn = connect()
    try:
        row = conn.execute(
            "SELECT id FROM city WHERE name=? ORDER BY id", (text,)).fetchone()
        return int(row[0]) if row else 0
    finally:
        conn.close()


def country_name(country_id) -> str:
    if not country_id:
        return ""
    conn = connect()
    try:
        row = conn.execute("SELECT name FROM country WHERE id=?",
                           (int(country_id),)).fetchone()
        return row[0] if row else ""
    finally:
        conn.close()


def record_occupy(city_id, country_id, user_cnt=None, fetched_at=None):
    """记下这座城当前被哪个国家占着。不改目录表里的原属国。"""
    try:
        conn = connect(timeout=2)
    except sqlite3.OperationalError as exc:
        log.info("写归属国时 sqlite 忙，跳过：%s", exc)
        return
    try:
        conn.execute(
            "INSERT INTO city_occupy(city_id, occupy_country, user_cnt, fetched_at) "
            "VALUES (?,?,?,?) "
            "ON CONFLICT(city_id) DO UPDATE SET "
            "occupy_country=excluded.occupy_country, "
            "user_cnt=excluded.user_cnt, fetched_at=excluded.fetched_at",
            (int(city_id), country_id, user_cnt, fetched_at or now_ts()))
        conn.commit()
    except sqlite3.OperationalError as exc:
        log.info("写归属国时 sqlite 忙，跳过：%s", exc)
    finally:
        conn.close()


def neighbors(city_id: int) -> set:
    """官方 CityData.nearCity。同一座城不算邻居，用 can_reach 判断能不能打。"""
    ensure_catalog()
    conn = connect()
    try:
        row = conn.execute("SELECT near_city FROM city WHERE id=?",
                           (int(city_id),)).fetchone()
        return set(_parse_near(row[0] if row else ""))
    finally:
        conn.close()


def fort_locked(city_id) -> bool:
    """编号第 2 位是 1 或 2 的城，不是自己国家时不能占领。

    编号以 9 开头的是马奇诺及周边，可以攻打和占领，不受第 2 位限制。
    """
    s = str(int(city_id or 0))
    if s.startswith("9"):
        return False
    return len(s) > 1 and s[1] in "12"


def can_reach(here, there) -> bool:
    """自己所在城能否打到目标城：同城，或官方连接城市（双向）。"""
    here, there = int(here or 0), int(there or 0)
    if not here or not there:
        return False
    if here == there:
        return True
    return there in neighbors(here) or here in neighbors(there)


def city_map() -> dict:
    """id → {name, owner, near}。归属优先用占领记录，没有则用原属国。边补成双向。"""
    ensure_catalog()
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT c.id, c.name, IFNULL(c.country_id,0), "
            "o.occupy_country, o.user_cnt, c.near_city "
            "FROM city c LEFT JOIN city_occupy o ON o.city_id=c.id"
        ).fetchall()
    finally:
        conn.close()
    g = {}
    for cid, name, home, occ, users, near in rows:
        cid = int(cid)
        g[cid] = {
            "name": name or "",
            "home": int(home or 0),
            "owner": int(occ) if isinstance(occ, int) else int(home or 0),
            "users": int(users) if isinstance(users, int) else 0,
            "near": set(_parse_near(near)),
        }
    for cid, info in list(g.items()):
        info["near"] = {n for n in info["near"] if n in g and n != cid}
    for cid, info in g.items():
        for n in info["near"]:
            g[n]["near"].add(cid)
    return g


def plan_route(here, target, my_country, avoid=None, avoid_why=None) -> dict:
    """规划从当前城打到目标城的走法。只算路线，不发移动包。

    归属国与自己相同的城可以直接经过。别国的城要先占领，才能落脚或当走廊。
    编号第 2 位是 1 或 2、又不是自己国家的城不能占领，也不能借道。
    编号以 9 开头的马奇诺及周边城例外，可以攻打和占领。
    原属国是 21（黑暗联盟）的城例外，可以占领。
    目标城本身不必走进去，站在相邻城就能打。先走最短：少占领，再少走几步。
    avoid 里的城是已经打不过的，这条路不再经过。
    """
    import heapq

    here, target = int(here or 0), int(target or 0)
    my = int(my_country or 0)
    g = city_map()
    out = {"here": here, "target": target, "my": my, "可打": False,
           "落点": 0, "路径": [], "须占领": [], "原因": ""}

    def label(cid):
        info = g.get(cid) or {}
        return f"{cid} {info.get('name') or ''}".strip()

    if here not in g or target not in g:
        out["原因"] = "起点或目标不在城市目录里"
        return out
    if not my:
        out["原因"] = "没有自己的国家ID"
        return out

    def mine(cid):
        return g[cid]["owner"] == my

    skip = {int(c) for c in (avoid or ())}
    why = {}
    for key, name in (avoid_why or {}).items():
        try:
            cid = int(key)
        except (TypeError, ValueError):
            continue
        text = str(name or "").strip()
        if cid > 0 and text:
            why[cid] = text

    def is_fort(cid):
        home = g[cid].get("home") or 0
        return fort_locked(cid) and not mine(cid) and home != 21

    def blocked(cid):
        return cid in skip or is_fort(cid)

    def search(forbid):
        pq = [(0, 0, here)]          # (须占领数, 步数, 城市)
        best = {here: (0, 0)}
        prev = {here: None}
        found = None
        while pq:
            occ, hops, u = heapq.heappop(pq)
            if (occ, hops) != best.get(u):
                continue
            if u == target or target in g[u]["near"]:
                found = u
                break
            for v in g[u]["near"]:
                if v == target or forbid(v):
                    continue
                add = 0 if mine(v) else 1
                nxt = (occ + add, hops + 1)
                if nxt < best.get(v, (10 ** 9, 10 ** 9)):
                    best[v] = nxt
                    prev[v] = u
                    heapq.heappush(pq, (*nxt, v))
        if found is None:
            return None
        path = []
        cur = found
        while cur is not None:
            path.append(cur)
            cur = prev[cur]
        path.reverse()
        return path

    path = search(blocked)
    if path is None:
        opened = search(lambda cid: False)
        parts = []
        forts = []
        for cid in opened or []:
            if cid == here:
                continue
            if cid in skip:
                who = why.get(cid) or ""
                if who:
                    parts.append(f"{label(cid)} 有 {who} 挡路")
                else:
                    parts.append(f"{label(cid)} 有打不过的人挡路")
            elif is_fort(cid):
                forts.append(label(cid))
        if forts:
            shown = "、".join(forts[:6])
            if len(forts) > 6:
                shown += f" 等 {len(forts)} 座城"
            parts.append(
                f"{shown} 不是自己国家，编号第2位是1或2，不能占领，也不能借道")
        if parts:
            out["原因"] = f"从 {label(here)} 到 {label(target)} 没有通路。" + "；".join(parts)
        else:
            out["原因"] = f"从 {label(here)} 到 {label(target)} 没有通路。城市之间没有相连的路"
        return out
    found = path[-1]
    must = [c for c in path if c != here and not mine(c)]
    out["落点"] = found
    out["路径"] = path
    out["须占领"] = must
    out["可打"] = not must
    via = " → ".join(label(c) for c in path)
    if must:
        block = " → ".join(label(c) for c in must)
        out["原因"] = (f"还不能直接打。先按顺序占领 {block}，"
                      f"再沿 {via} 走到 {label(found)} 打 {label(target)}")
    elif found == here:
        out["原因"] = f"人已经在 {label(here)}，可以直接打 {label(target)}"
    else:
        out["原因"] = f"沿同国城市 {via} 走到 {label(found)}，就能打 {label(target)}"
    return out


def format_route(plan) -> list:
    """把 plan_route 的结果画成从上到下的路线，每行一条，方便打进日志。"""
    lines = []
    if plan.get("原因"):
        lines.append(plan["原因"])
    path = plan.get("路径") or []
    if not path:
        return lines
    g = city_map()
    conn = connect(readonly=True)
    try:
        countries = {int(i): n for i, n in conn.execute(
            "SELECT id, name FROM country")}
    finally:
        conn.close()
    here, target = plan.get("here"), plan.get("target")
    must = set(plan.get("须占领") or [])

    def one(cid, tag):
        info = g.get(cid) or {}
        owner = countries.get(info.get("owner") or 0) or "未知"
        return f"{cid} {info.get('name') or ''}（{owner}）  [{tag}]"

    for i, cid in enumerate(path):
        if i:
            hop = "须占领后通过" if cid in must else "同国，直接通过"
            lines.append(f"   |  {hop}")
            lines.append("   v")
        tags = []
        if cid == here:
            tags.append("起点")
        if cid == plan.get("落点"):
            tags.append("落点")
        if cid in must:
            tags.append("须占领")
        if cid == target:
            tags.append("目标")
        lines.append(one(cid, "·".join(tags) or "经过"))
    if target not in path:
        lines.append("   |  相邻，从落点打")
        lines.append("   v")
        lines.append(one(target, "目标"))
    return lines


def list_cities() -> list:
    """[(id, name, country_id, country_name), ...] 按 id 排。"""
    ensure_catalog()
    conn = connect()
    try:
        return conn.execute(
            "SELECT c.id, c.name, c.country_id, IFNULL(n.name,'') "
            "FROM city c LEFT JOIN country n ON n.id=c.country_id "
            "ORDER BY c.id").fetchall()
    finally:
        conn.close()


def upsert_players(city_id: int, players: list, fetched_at: str, page=None):
    """写入一页玩家。同一座城从第 0 页拉全量且成功结束后，再调 drop_stale。"""
    if not players:
        return 0
    city_id = int(city_id)
    rows = []
    for p in players:
        uid = str(p.get("uid") or "").strip()
        if not uid:
            continue
        pg = p.get("page") if p.get("page") is not None else page
        rows.append((
            uid, city_id, p.get("name"), p.get("lvl"), p.get("morale"),
            p.get("combatPowerValue"), p.get("countryID"), p.get("vipType"),
            p.get("vipLevel"), p.get("officerPosition"), p.get("leaguePoint"),
            p.get("leagueTitle"), p.get("pic"), fetched_at, pg,
        ))
    if not rows:
        return 0
    conn = connect()
    try:
        conn.executemany(
            "INSERT INTO player(uid, city_id, name, lvl, morale, combat_power, "
            "country_id, vip_type, vip_level, officer_position, league_point, "
            "league_title, pic, fetched_at, page) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(uid, city_id) DO UPDATE SET "
            "name=excluded.name, lvl=excluded.lvl, morale=excluded.morale, "
            "combat_power=excluded.combat_power, country_id=excluded.country_id, "
            "vip_type=excluded.vip_type, vip_level=excluded.vip_level, "
            "officer_position=excluded.officer_position, "
            "league_point=excluded.league_point, league_title=excluded.league_title, "
            "pic=excluded.pic, fetched_at=excluded.fetched_at, page=excluded.page, "
            "absent=0",
            rows)
        conn.commit()
        return len(rows)
    finally:
        conn.close()


def drop_stale(city_id: int, fetched_at: str) -> int:
    """整城拉完后，这次没再见到的人记成不在，行还留着。名字先补到订阅上。"""
    conn = connect()
    try:
        conn.execute(
            "UPDATE watch_sub SET name=("
            " SELECT p.name FROM player p"
            " WHERE p.uid=watch_sub.uid AND p.city_id=? AND p.fetched_at<?"
            " AND TRIM(IFNULL(p.name,''))!='' LIMIT 1"
            ") WHERE TRIM(IFNULL(name,''))='' AND uid IN ("
            " SELECT uid FROM player WHERE city_id=? AND fetched_at<?"
            " AND TRIM(IFNULL(name,''))!=''"
            ")",
            (int(city_id), fetched_at, int(city_id), fetched_at))
        cur = conn.execute(
            "UPDATE player SET absent=1 WHERE city_id=? AND fetched_at<? "
            "AND IFNULL(absent,0)=0",
            (int(city_id), fetched_at))
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def now_ts() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def beijing_now():
    return datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=8)))


def beijing_day() -> str:
    return beijing_now().strftime("%Y-%m-%d")


def beijing_clock() -> str:
    return beijing_now().strftime("%H:%M")


TIERS = ("初级", "中级", "高级", "高级pro", "监控")
LOOK_TIER = "监控"


def attack_tier(tier: str) -> bool:
    """中级、高级和高级pro可以使用远程扫码攻打。"""
    return (tier or "初级") in ("中级", "高级", "高级pro")


def high_tier(tier: str) -> bool:
    """高级和高级pro可以使用自动索敌、自动锁敌和清城高级配置。"""
    return (tier or "初级") in ("高级", "高级pro")


def base_tier(tier: str) -> bool:
    """只有高级pro可以看到和使用活动助手、基地战。"""
    return (tier or "") == "高级pro"


def look_tier(tier: str) -> bool:
    """监控等级不绑定攻打 QQ。进来可以查敌人页码，也可以监控敌人。"""
    return (tier or "") == LOOK_TIER


def can_watch(user: dict) -> bool:
    """管理员始终可以监控敌人。别的账号要单独打开，监控等级直接可以。"""
    return bool(user.get("admin")) or bool(user.get("watch_on")) or look_tier(user.get("tier") or "")


def can_page(user: dict) -> bool:
    """查敌人在城市第几页。只有监控等级可以，不跟着管理员或监控敌人的勾选走。"""
    return look_tier(user.get("tier") or "")


def can_squad(user: dict) -> bool:
    """初级、中级、高级、高级pro 登录后可以用国战组队。监控等级不行。管理员可以。"""
    if not user:
        return False
    if user.get("admin"):
        return True
    return not look_tier(user.get("tier") or "")


def can_soul_token(user: dict) -> bool:
    """管理员始终可以买军魂领悟令。别的账号要单独打开。"""
    return bool(user.get("admin")) or bool(user.get("soul_token_on"))


def soul_token_allowed(user_id: int) -> bool:
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT IFNULL(admin,0), IFNULL(soul_token_on,0) FROM app_user WHERE id=?",
            (int(user_id or 0),)).fetchone()
    finally:
        conn.close()
    return bool(row and (row[0] or row[1]))


def user_tier(user_id: int) -> str:
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT IFNULL(tier,'初级') FROM app_user WHERE id=?",
            (int(user_id),)).fetchone()
    finally:
        conn.close()
    return (row[0] if row else "") or "初级"


def account_expired(expires_at: str) -> bool:
    """有效期是北京时间的日期，这一天仍然有效。空表示不限期。

    月和日可以不补零，例如 2026-11-9。比较前先补成 2026-11-09，
    否则没补零的日期用字符串比较会排错。写错的日期算过期。
    """
    day = (expires_at or "").strip()[:10].strip()
    if not day:
        return False
    try:
        parsed = datetime.strptime(day, "%Y-%m-%d").date()
    except ValueError:
        return True
    return parsed.isoformat() < beijing_day()


def expiry_deadline_ms(expires_at: str):
    """有效期截止的 Unix 毫秒。空表示不限期，返回 None。写错的日期返回 0。

    库存的是北京时间日期，这一天仍然有效，到次日 0 点才算过。
    """
    day = (expires_at or "").strip()[:10].strip()
    if not day:
        return None
    try:
        ended = datetime.strptime(day, "%Y-%m-%d") + timedelta(days=1)
    except ValueError:
        return 0
    return int(ended.replace(tzinfo=timezone(timedelta(hours=8))).timestamp() * 1000)


def sync_clock(user_id: int, mono_ms) -> dict:
    """用单调计时和库里的时间差，算出这个账号的会员还剩多少毫秒。

    mono_ms 是本地软件单调递增计时器的读数，单位毫秒。
    第一次把时间差记成当时的服务器时刻减去 mono_ms。
    之后的真实时刻是 mono_ms 加上这份时间差。
    计时比上次小，或停在原地，就改用已经对齐过的时刻和服务器时刻中更晚的一个，
    再按这个时刻重写时间差。
    有效期空着表示不限期，remaining_ms 为 None。
    """
    if isinstance(mono_ms, bool):
        raise ValueError("单调计时要是非负整数毫秒")
    if isinstance(mono_ms, float):
        if not mono_ms.is_integer():
            raise ValueError("单调计时要是非负整数毫秒")
        mono_ms = int(mono_ms)
    elif isinstance(mono_ms, str):
        text = mono_ms.strip()
        if not text.isdigit():
            raise ValueError("单调计时要是非负整数毫秒")
        mono_ms = int(text)
    if not isinstance(mono_ms, int) or mono_ms < 0 or mono_ms > 10**15:
        raise ValueError("单调计时要是非负整数毫秒")
    user_id = int(user_id)
    server_ms = int(time.time() * 1000)
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        user = conn.execute(
            "SELECT IFNULL(expires_at,''), IFNULL(tier,'初级') FROM app_user WHERE id=?",
            (user_id,)).fetchone()
        if not user:
            raise ValueError("账号不存在")
        expires_at, tier = user[0] or "", user[1] or "初级"
        row = conn.execute(
            "SELECT delta_ms, mono_ms, seen_ms FROM app_clock WHERE user_id=?",
            (user_id,)).fetchone()
        if row is None:
            seen = server_ms
            delta = server_ms - mono_ms
        elif mono_ms < int(row[1]):
            seen = max(int(row[2]), server_ms)
            delta = seen - mono_ms
        else:
            seen = max(mono_ms + int(row[0]), server_ms, int(row[2]))
            delta = seen - mono_ms
        conn.execute(
            "INSERT OR REPLACE INTO app_clock(user_id, delta_ms, mono_ms, seen_ms, updated_at) "
            "VALUES (?,?,?,?,?)",
            (user_id, int(delta), int(mono_ms), int(seen), now_ts()))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    deadline = expiry_deadline_ms(expires_at)
    if deadline is None:
        remaining = None
        expired = False
    else:
        remaining = deadline - seen
        if remaining < 0:
            remaining = 0
        expired = remaining == 0
    return {
        "ok": True,
        "tier": tier,
        "expires_at": expires_at,
        "unlimited": deadline is None,
        "expired": expired,
        "remaining_ms": remaining,
        "delta_ms": int(delta),
    }


def beijing_ts(ts: str) -> str:
    """库存 UTC（末尾 Z）换成北京时间，给页面显示。"""
    if not ts:
        return ""
    try:
        dt = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return ts
    return dt.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")


def _password_hash(password: str, salt: str = "") -> str:
    import hashlib
    import secrets
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 120000)
    return f"{salt}${dk.hex()}"


def create_user(username: str, password: str, expires_at: str = "", tier: str = "初级"):
    """创建账号。用户名已存在返回 None。expires_at 为北京时间日期，空表示不限期。"""
    conn = connect()
    try:
        picked = tier or "初级"
        cur = conn.execute(
            "INSERT INTO app_user(username, password_hash, expires_at, tier, hold_all, region, created_at) "
            "VALUES (?,?,?,?,1,?,?)",
            (username, _password_hash(password), (expires_at or "").strip(),
             picked, 1 if look_tier(picked) else 0, now_ts()))
        conn.commit()
        return int(cur.lastrowid)
    except sqlite3.IntegrityError:
        return None
    finally:
        conn.close()


def set_user_admin(username: str, on: bool) -> bool:
    """打开或关掉扫描安排权限。没有这个用户返回 False。"""
    conn = connect()
    try:
        cur = conn.execute(
            "UPDATE app_user SET admin=? WHERE username=?",
            (1 if on else 0, username))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def set_user_tier(username: str, tier: str) -> bool:
    """把账号标成初级、中级、高级、高级pro 或监控。没有这个用户返回 False。"""
    conn = connect()
    try:
        if look_tier(tier):
            cur = conn.execute(
                "UPDATE app_user SET tier=?, "
                "region=CASE WHEN IFNULL(region,0)=0 THEN 1 ELSE region END "
                "WHERE username=?",
                (tier, username))
        else:
            cur = conn.execute(
                "UPDATE app_user SET tier=? WHERE username=?", (tier, username))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def guide_seen_ids(user_id: int) -> list:
    """这个登录账号确认过的功能说明 id。没记过是空列表。"""
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT IFNULL(guide_seen,'') FROM app_user WHERE id=?",
            (int(user_id),)).fetchone()
    finally:
        conn.close()
    if not row or not str(row[0] or "").strip():
        return []
    try:
        data = json.loads(row[0])
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    out = []
    for item in data:
        name = str(item or "").strip()
        if name and name not in out:
            out.append(name)
    return out


def mark_guide_seen(user_id: int, guide_id: str) -> str:
    """记下这个登录账号看过一条说明。成功返回空字符串。"""
    guide_id = str(guide_id or "").strip()
    user_id = int(user_id or 0)
    if user_id <= 0 or not guide_id:
        return "没有这条说明"
    seen = guide_seen_ids(user_id)
    if guide_id not in seen:
        seen.append(guide_id)
    conn = connect()
    try:
        cur = conn.execute(
            "UPDATE app_user SET guide_seen=? WHERE id=?",
            (json.dumps(seen, ensure_ascii=False), user_id))
        conn.commit()
        if cur.rowcount != 1:
            return "没有这个账号"
    finally:
        conn.close()
    return ""


def set_member_tier(user_id: int, tier: str) -> str:
    """改这个登录账号的会员等级。成功返回空字符串。"""
    user_id = int(user_id or 0)
    if user_id <= 0:
        return "没有这个账号"
    tier = str(tier or "").strip()
    if tier not in TIERS:
        return "会员等级只能是初级、中级、高级、高级pro、监控"
    conn = connect()
    try:
        if look_tier(tier):
            cur = conn.execute(
                "UPDATE app_user SET tier=?, "
                "region=CASE WHEN IFNULL(region,0)=0 THEN 1 ELSE region END "
                "WHERE id=?",
                (tier, user_id))
        else:
            cur = conn.execute(
                "UPDATE app_user SET tier=? WHERE id=?", (tier, user_id))
        conn.commit()
        if cur.rowcount != 1:
            return "没有这个账号"
    finally:
        conn.close()
    log.info("登录账号 %s 的会员等级改为 %s", username_of(user_id), tier)
    return ""


def set_user_expiry(username: str, expires_at: str) -> bool:
    """改这个账号的有效期。没有这个用户返回 False。"""
    conn = connect()
    try:
        cur = conn.execute(
            "UPDATE app_user SET expires_at=? WHERE username=?",
            ((expires_at or "").strip(), username))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def _add_calendar_month(day):
    """日期加一个自然月。目标月没有这一天时，落到那个月的最后一天。"""
    year = day.year + (1 if day.month == 12 else 0)
    month = 1 if day.month == 12 else day.month + 1
    if month == 12:
        last = 31
    else:
        last = (datetime(year, month + 1, 1) - timedelta(days=1)).day
    return day.replace(year=year, month=month, day=min(day.day, last))


def apply_member_expiry(user_id: int, action: str, expires_at: str = "") -> str:
    """改成员有效期。action 为 expire、month 或 custom。成功返回空字符串。

    expire 写成北京时间的昨天，账号马上算过期。
    month 在仍有效的日期上加一个自然月；没填或已经过期，从今天起加一个月。
    custom 必须是 YYYY-MM-DD，这一天仍然有效。
    """
    user_id = int(user_id or 0)
    if user_id <= 0:
        return "没有这个账号"
    action = str(action or "").strip()
    today = datetime.strptime(beijing_day(), "%Y-%m-%d").date()
    if action == "expire":
        target = today - timedelta(days=1)
    elif action == "month":
        target = None
    elif action == "custom":
        text = str(expires_at or "").strip()[:10]
        if not text:
            return "请选一个日期"
        try:
            target = datetime.strptime(text, "%Y-%m-%d").date()
        except ValueError:
            return "有效期要写成 2026-12-31 这种日期"
        if target.isoformat() != text:
            return "有效期要写成 2026-12-31 这种日期"
    else:
        return "有效期操作不对"
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT IFNULL(expires_at,''), username FROM app_user WHERE id=?",
            (user_id,)).fetchone()
        if not row:
            conn.rollback()
            return "没有这个账号"
        if action == "month":
            base = today
            stored = (row[0] or "").strip()[:10]
            if stored and not account_expired(stored):
                try:
                    base = datetime.strptime(stored, "%Y-%m-%d").date()
                except ValueError:
                    base = today
            target = _add_calendar_month(base)
        cur = conn.execute(
            "UPDATE app_user SET expires_at=? WHERE id=?",
            (target.isoformat(), user_id))
        conn.commit()
        if cur.rowcount != 1:
            return "没有这个账号"
        name = row[1]
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    log.info("登录账号 %s 的有效期改为 %s", name, target.isoformat())
    return ""


def list_members() -> list:
    """全部登录账号。给管理员看页面配置，不含密码。"""
    conn = connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT id, username, IFNULL(qq_target,''), IFNULL(expires_at,''), "
            "IFNULL(tier,'初级'), IFNULL(admin,0), IFNULL(auto_lock,0), "
            "IFNULL(hold_min,0), IFNULL(hold_all,0), IFNULL(card_max,100), "
            "IFNULL(retreat_mode,'hops'), IFNULL(retreat_hops,3), "
            "IFNULL(retreat_city,0), IFNULL(retreat_fail,0), "
            "IFNULL(lock_cards,3), IFNULL(modo_cards,0), IFNULL(region,0), "
            "IFNULL(off_at,''), IFNULL(attack_qq,''), IFNULL(daily_at,''), "
            "storm_cap, IFNULL(storm_used,0), IFNULL(storm_day,''), "
            "IFNULL(modo_at,''), IFNULL(desk_test,0), IFNULL(watch_on,0), "
            "IFNULL(soul_token_on,0) "
            "FROM app_user ORDER BY id").fetchall()
    finally:
        conn.close()
    items = []
    for row in rows:
        items.append({
            "id": int(row[0]),
            "username": row[1],
            "qq_target": row[2],
            "expires_at": row[3],
            "tier": row[4],
            "admin": bool(row[5]),
            "auto_lock": bool(row[6]),
            "hold_min": int(row[7] or 0),
            "hold_all": bool(row[8]),
            "card_max": int(row[9] if row[9] is not None else 100),
            "retreat_mode": row[10] or "hops",
            "retreat_hops": int(row[11] or 3),
            "retreat_city": int(row[12] or 0),
            "retreat_fail": bool(row[13]),
            "lock_cards": int(row[14] if row[14] is not None else 3),
            "modo_cards": int(row[15] if row[15] is not None else 0),
            "region": int(row[16] or 0),
            "off_at": str(row[17] or "").strip(),
            "attack_qq": str(row[18] or "").strip(),
            "daily_at": str(row[19] or "").strip(),
            "storm_cap": None if row[20] is None else int(row[20]),
            "storm_used": int(row[21] or 0) if str(row[22] or "") == beijing_day() else 0,
            "modo_at": str(row[23] or "").strip(),
            "desk_test": bool(row[24]),
            "watch_on": bool(row[25]),
            "soul_token_on": bool(row[26]),
        })
    return items


def reset_member_settings(user_id: int) -> str:
    """把这个登录账号自己改过的页面配置清回默认。

    用户名、密码、档位、有效期、管理和攻打 QQ 不动。成功返回空字符串。
    """
    user_id = int(user_id or 0)
    if user_id <= 0:
        return "没有这个账号"
    conn = connect()
    try:
        cur = conn.execute(
            "UPDATE app_user SET "
            "qq_target='', feishu_webhook='', qq_api='', qq_token='', "
            "auto_lock=0, hold_min=0, hold_all=1, card_max=100, "
            "retreat_mode='hops', retreat_hops=3, retreat_city=0, retreat_fail=0, "
            "lock_cards=3, "
            "clear_mode='head', clear_from=1, clear_to=5, clear_wait=0, clear_scan=0, "
            "clear_retreat_mode='off', clear_retreat_hops=3, clear_retreat_city=0, "
            "clear_retreat_fail=0, modo_cards=0, away_morale=100, ap_card_line=500, "
            "clear_prio_vip=0, clear_prio_officer=0, clear_officer_only=0, daily_switch=NULL, "
            "daily_at='', daily_last='', modo_at='', modo_last='', off_at='', "
            "open_cards='', clean_items='', drop_items='' "
            "WHERE id=?",
            (user_id,))
        if cur.rowcount != 1:
            conn.commit()
            return "没有这个账号"
        conn.execute("DELETE FROM clear_prio WHERE user_id=?", (user_id,))
        conn.commit()
    finally:
        conn.close()
    log.info("已清空登录账号 %s 的页面配置", username_of(user_id))
    return ""


def admin_create_member(username: str, password: str, tier: str = "初级",
                        expires_at: str = "") -> str:
    """管理员手动建登录账号。成功返回空字符串。不设管理权限。"""
    import re
    username = str(username or "").strip()
    password = str(password or "")
    tier = str(tier or "").strip() or "初级"
    expires_at = str(expires_at or "").strip()[:10]
    if not re.fullmatch(r"[A-Za-z0-9_\u4e00-\u9fff]{2,32}", username):
        return "用户名用 2 到 32 位字母、数字或中文"
    if len(password) < 6 or len(password) > 72:
        return "密码至少 6 位"
    if tier not in TIERS:
        return "会员等级只能是初级、中级、高级、高级pro、监控"
    if expires_at:
        try:
            day = datetime.strptime(expires_at, "%Y-%m-%d").date()
        except ValueError:
            return "有效期要写成 2026-12-31 这种日期"
        if day.isoformat() != expires_at:
            return "有效期要写成 2026-12-31 这种日期"
    uid = create_user(username, password, expires_at, tier)
    if uid is None:
        return "这个用户名已经有了"
    log.info("管理员创建了登录账号 %s，%s，有效期 %s",
             username, tier, expires_at or "不限期")
    return ""


def delete_member(user_id: int, actor_id: int = 0) -> str:
    """删掉这个登录账号，以及它的订单、订阅、会话和页面配置。成功返回空字符串。"""
    user_id = int(user_id or 0)
    actor_id = int(actor_id or 0)
    if user_id <= 0:
        return "没有这个账号"
    if actor_id == user_id:
        return "不能删除当前登录的管理员"
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT username FROM app_user WHERE id=?", (user_id,)).fetchone()
        if not row:
            conn.rollback()
            return "没有这个账号"
        name = row[0]
        for table in (
            "watch_sub", "clear_prio", "app_session", "app_clock", "app_login",
            "lock_card_use", "storm_reject", "atk_order", "daily_job",
        ):
            conn.execute(f"DELETE FROM {table} WHERE user_id=?", (user_id,))
        cur = conn.execute("DELETE FROM app_user WHERE id=?", (user_id,))
        if cur.rowcount != 1:
            conn.rollback()
            return "没有这个账号"
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    log.info("管理员删除了登录账号 %s", name)
    return ""


def login_user(username: str, password: str):
    """密码正确返回 session token。密码不对返回 None，账号过期返回 False。"""
    import secrets
    conn = connect()
    try:
        row = conn.execute(
            "SELECT id, password_hash, IFNULL(expires_at,'') FROM app_user WHERE username=?",
            (username,)).fetchone()
        if not row:
            return None
        salt, digest = row[1].split("$", 1)
        if not secrets.compare_digest(_password_hash(password, salt).split("$", 1)[1], digest):
            return None
        if account_expired(row[2]):
            return False
        token = secrets.token_urlsafe(32)
        conn.execute(
            "INSERT INTO app_session(token, user_id, created_at) VALUES (?,?,?)",
            (token, row[0], now_ts()))
        conn.commit()
        return token
    finally:
        conn.close()


def change_password(user_id: int, current, new, keep_token: str = "", reset: bool = False) -> str:
    """改登录密码。成功返回空字符串。别的登录态作废，这一次留下。

    reset 为真时不核对当前密码，只给管理页重置成员密码。
    """
    import secrets
    current = "" if current is None else str(current)
    new = "" if new is None else str(new)
    if len(new) < 6 or len(new) > 72:
        return "密码至少 6 位"
    user_id = int(user_id or 0)
    if user_id <= 0:
        return "没有这个账号" if reset else "当前密码不对"
    conn = connect()
    try:
        row = conn.execute(
            "SELECT password_hash FROM app_user WHERE id=?",
            (user_id,)).fetchone()
        stored = str(row[0] or "") if row else ""
        if not row or (not reset and "$" not in stored):
            return "没有这个账号" if reset and not row else "当前密码不对"
        if "$" in stored:
            salt, digest = stored.split("$", 1)
            if not reset and not secrets.compare_digest(
                    _password_hash(current, salt).split("$", 1)[1], digest):
                return "当前密码不对"
            # 管理页是把密码设成指定的值。管理员不知道旧密码，和原来一样也照样写入。
            if not reset and secrets.compare_digest(
                    _password_hash(new, salt).split("$", 1)[1], digest):
                return "新密码要和当前密码不一样"
        conn.execute(
            "UPDATE app_user SET password_hash=? WHERE id=?",
            (_password_hash(new), user_id))
        keep = str(keep_token or "")
        if keep:
            conn.execute(
                "DELETE FROM app_session WHERE user_id=? AND token!=?",
                (user_id, keep))
        else:
            conn.execute("DELETE FROM app_session WHERE user_id=?", (user_id,))
        conn.commit()
    finally:
        conn.close()
    if reset:
        log.info("管理员改了登录账号 %s 的密码", username_of(user_id))
    return ""


def user_by_token(token: str, allow_expired: bool = False):
    if not token:
        return None
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT u.id, u.username, IFNULL(u.qq_target,''), IFNULL(u.expires_at,''), "
            "IFNULL(u.tier,'初级'), IFNULL(u.admin,0), IFNULL(u.auto_lock,0), "
            "IFNULL(u.hold_min,0), IFNULL(u.hold_all,0), IFNULL(u.card_max,100), "
            "IFNULL(u.retreat_mode,'hops'), IFNULL(u.retreat_hops,3), IFNULL(u.retreat_city,0), "
            "IFNULL(u.retreat_fail,0), "
            "IFNULL(u.lock_cards,3), IFNULL(u.modo_cards,0), IFNULL(u.region,0), "
            "IFNULL(u.off_at,''), IFNULL(u.desk_test,0), IFNULL(u.watch_on,0), "
            "IFNULL(u.soul_token_on,0) "
            "FROM app_session s JOIN app_user u ON u.id=s.user_id WHERE s.token=?",
            (token,)).fetchone()
        if not row or (account_expired(row[3]) and not allow_expired):
            return None
        return {"id": row[0], "username": row[1], "qq_target": row[2],
                "expires_at": row[3], "tier": row[4], "admin": bool(row[5]),
                "auto_lock": bool(row[6]), "hold_min": int(row[7] or 0),
                "hold_all": bool(row[8]),
                "card_max": int(row[9] if row[9] is not None else 100),
                "retreat_mode": row[10] or "hops",
                "retreat_hops": int(row[11] or 3),
                "retreat_city": int(row[12] or 0),
                "retreat_fail": bool(row[13]),
                "lock_cards": int(row[14] if row[14] is not None else 3),
                "modo_cards": int(row[15] if row[15] is not None else 0),
                "region": int(row[16] or 0),
                "off_at": str(row[17] or "").strip(),
                "desk_test": bool(row[18]),
                "watch_on": bool(row[19]),
                "soul_token_on": bool(row[20])}
    finally:
        conn.close()


def user_region(user_id: int) -> int:
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT IFNULL(region,0) FROM app_user WHERE id=?",
            (int(user_id),)).fetchone()
        return int(row[0] or 0) if row else 0
    finally:
        conn.close()


def _fix_region_face(conn) -> None:
    """以前把链接里的 region 原样当成区号。玩家说的区号要加 1，只改一次。"""
    conn.execute("BEGIN IMMEDIATE")
    row = conn.execute(
        "SELECT 1 FROM atk_signal WHERE name='region_face'").fetchone()
    if row:
        conn.commit()
        return
    conn.execute("UPDATE app_user SET region = region + 1 WHERE region > 0")
    conn.execute(
        "INSERT INTO atk_signal(name, value, at) VALUES ('region_face', '1', ?)",
        (now_ts(),))
    conn.commit()


def note_game_region(user_id: int, region) -> None:
    """攻打号打开游戏页后，把区号记到这个登录账号。

    链接里的 region 从 0 起算，玩家说的区号是它加 1。1 区就是链接里的 0。
    认不出就不改。下次连接按这里的区号去要游戏页，页里实际返回的再写回来。
    """
    user_id = int(user_id or 0)
    text = str(region if region is not None else "").strip()
    if user_id <= 0 or not text:
        return
    try:
        raw = int(text)
    except (TypeError, ValueError):
        return
    if raw < 0:
        return
    face = raw + 1
    conn = connect()
    try:
        cur = conn.execute(
            "UPDATE app_user SET region=? WHERE id=? AND IFNULL(region,0)!=?",
            (face, user_id, face))
        conn.commit()
        changed = cur.rowcount
    finally:
        conn.close()
    if changed:
        log.info("登录账号 %s 的区服是 %s", username_of(user_id), face)


def set_user_region(user_id: int, face: int) -> None:
    """把这个登录账号后面攻打、保活用的区号改成玩家看到的区号。

    同一个攻打 QQ 绑了几个登录账号，一起改。已经连着的那次不断开，
    下次按现有登录再要游戏页时才带上新区。
    """
    user_id = int(user_id or 0)
    face = int(face)
    if user_id <= 0 or face <= 0:
        return
    uin = attack_qq_of(user_id)
    ids = users_bound_to_qq(uin) if uin.isdigit() else []
    if user_id not in ids:
        ids = [user_id] + ids
    conn = connect()
    try:
        for uid in ids:
            conn.execute(
                "UPDATE app_user SET region=? WHERE id=?",
                (face, int(uid)))
        conn.commit()
    finally:
        conn.close()
    log.info("登录账号 %s 的区服改成 %s", username_of(user_id), face)


def open_session(username: str) -> str:
    """给账号发一张登录态。没有这个账号就建一个，测试入口用，不校验密码。"""
    import secrets
    conn = connect()
    try:
        row = conn.execute(
            "SELECT id FROM app_user WHERE username=?", (username,)).fetchone()
        if row:
            user_id = row[0]
        else:
            cur = conn.execute(
                "INSERT INTO app_user(username, password_hash, hold_all, created_at) VALUES (?, ?, 1, ?)",
                (username, _password_hash(secrets.token_urlsafe(18)), now_ts()))
            user_id = int(cur.lastrowid)
        token = secrets.token_urlsafe(32)
        conn.execute(
            "INSERT INTO app_session(token, user_id, created_at) VALUES (?,?,?)",
            (token, user_id, now_ts()))
        conn.commit()
        return token
    finally:
        conn.close()


def note_login(user_id: int, ip: str, device: str, agent: str) -> None:
    """记下一次登录成功。每个账号只留最近 40 条。"""
    user_id = int(user_id or 0)
    if user_id <= 0:
        return
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO app_login(user_id, at, ip, device, agent) VALUES (?,?,?,?,?)",
            (user_id, now_ts(), str(ip or "")[:64], str(device or "")[:64],
             str(agent or "")[:300]))
        conn.execute(
            "DELETE FROM app_login WHERE user_id=? AND id NOT IN ("
            "SELECT id FROM app_login WHERE user_id=? ORDER BY id DESC LIMIT 40)",
            (user_id, user_id))
        conn.commit()
    finally:
        conn.close()


def list_logins(user_id: int) -> list:
    """这个账号最近的登录。时间是北京时间。device 只给标记前 8 位。"""
    conn = connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT at, ip, device, agent FROM app_login WHERE user_id=? "
            "ORDER BY id DESC LIMIT 15",
            (int(user_id or 0),)).fetchall()
    finally:
        conn.close()
    items = []
    for at, ip, device, agent in rows:
        text = agent or ""
        if "Edg/" in text:
            browser = "Edge"
        elif "Chrome/" in text:
            browser = "Chrome"
        elif "Firefox/" in text:
            browser = "Firefox"
        elif "Safari/" in text:
            browser = "Safari"
        else:
            browser = "其他浏览器"
        if "Windows" in text:
            system = "Windows"
        elif "Android" in text:
            system = "Android"
        elif "iPhone" in text:
            system = "iPhone"
        elif "iPad" in text:
            system = "iPad"
        elif "Mac OS" in text:
            system = "Mac"
        elif "Linux" in text:
            system = "Linux"
        else:
            system = ""
        items.append({
            "at": beijing_ts(at),
            "ip": ip or "",
            "device": (device or "")[:8],
            "browser": browser + (" · " + system if system else ""),
        })
    return items


def logout_token(token: str) -> None:
    if not token:
        return
    conn = connect()
    try:
        conn.execute("DELETE FROM app_session WHERE token=?", (token,))
        conn.commit()
    finally:
        conn.close()


def save_push(user_id: int, qq_target: str) -> None:
    """只存这个账号的接收 QQ。机器人地址和 Token 在服务器配置里。"""
    conn = connect()
    try:
        conn.execute(
            "UPDATE app_user SET qq_target=?, feishu_webhook='', qq_api='', qq_token='' "
            "WHERE id=?",
            (qq_target, int(user_id)))
        conn.commit()
    finally:
        conn.close()


def _known_player_name(conn, uid, city_id=0) -> str:
    """这个 UID 现在能查到的名字。先看这座城，再看别的城，最后看失败库。"""
    uid = str(uid or "").strip()
    if not uid:
        return ""
    row = None
    try:
        city_id = int(city_id or 0)
    except (TypeError, ValueError):
        city_id = 0
    if city_id > 0:
        row = conn.execute(
            "SELECT name FROM player WHERE uid=? AND city_id=? "
            "AND TRIM(IFNULL(name,''))!=''",
            (uid, city_id)).fetchone()
    if not row:
        row = conn.execute(
            "SELECT name FROM player WHERE uid=? AND TRIM(IFNULL(name,''))!='' "
            "ORDER BY fetched_at DESC LIMIT 1",
            (uid,)).fetchone()
    if not row:
        row = conn.execute(
            "SELECT name FROM atk_fail WHERE uid=? AND TRIM(IFNULL(name,''))!='' "
            "ORDER BY at DESC LIMIT 1",
            (uid,)).fetchone()
    return str(row[0] or "").strip() if row else ""


def _open_attack_rows(conn, user_id: int):
    """还没打完的订单。(城市, 是否自动索敌, 种类)。"""
    return conn.execute(
        "SELECT city_id, IFNULL(auto,0), IFNULL(kind,'') FROM atk_order "
        "WHERE user_id=? AND status IN ('pending','running','blocked','wait')",
        (int(user_id),)).fetchall()


def _auto_lock_cities(rows) -> set:
    """这些还没打完的订单里，自动索敌占了哪几座城。刷摩多不算。"""
    cities = set()
    for city_id, auto, kind in rows or []:
        if int(auto or 0) and str(kind or "") != "modo":
            cities.add(int(city_id or 0))
    return cities


def _attack_slots(rows) -> int:
    """还没打完的名额。手动攻打和刷摩多各占一条，同一座城的自动索敌合占一条。"""
    other = 0
    for _city_id, auto, kind in rows or []:
        if int(auto or 0) and str(kind or "") != "modo":
            continue
        other += 1
    return other + len(_auto_lock_cities(rows))


def _auto_enqueue_block(rows, city_id) -> str:
    """这座城还能不能再排自动索敌。能排返回空字符串。

    这座城已经有索敌时，再排同城的人不占新名额。
    不同的城最多两座。名额已经被手动攻打或刷摩多占满时，新的城也不排。
    """
    city_id = int(city_id or 0)
    cities = _auto_lock_cities(rows)
    if city_id in cities:
        return ""
    if len(cities) >= 2:
        return "最多同时两座城的索敌"
    if _attack_slots(rows) >= 2:
        return "最多同时两条攻打订单"
    return ""


def add_attack_order(user_id: int, city_id: int, uid: str, cards=None) -> str:
    """提交一条远程扫码攻打。还没打完的名额最多两条。成功返回空字符串。

    同一座城的自动索敌合占一条名额。手动攻打和刷摩多各占一条。

    线程已经退出时，等通路和中断的手动单改回排队。同一城同一人已经在排队就不再加。
    """
    if cards is None:
        cards = 100
    user_id = int(user_id)
    uid = str(uid).strip()
    city_id = int(city_id)
    if shutdown_due(user_id):
        return "已定时关闭，不再执行任务"
    if not attack_in_keepalive(user_id):
        return "不在保活，下了订单游戏也登不进去"
    online = proc_online(user_id)
    if not online:
        skip_unfinished_auto(user_id)
    conn = connect()
    try:
        now = now_ts()
        conn.execute("BEGIN IMMEDIATE")
        if not online:
            cur = conn.execute(
                "UPDATE atk_order SET status='pending', updated_at=? "
                "WHERE user_id=? AND IFNULL(auto,0)=0 AND status IN ('blocked','running')",
                (now, user_id))
            if cur.rowcount:
                log.info("登录账号 %s 的攻打线程不在，%d 条等通路或中断的订单改回排队",
                         username_of(user_id), cur.rowcount)
        dup = conn.execute(
            "SELECT 1 FROM atk_order WHERE user_id=? AND city_id=? AND IFNULL(uid,'')=? "
            "AND status IN ('pending','running','blocked','wait')",
            (user_id, city_id, uid)).fetchone()
        if dup:
            conn.commit()
            return ""
        if _attack_slots(_open_attack_rows(conn, user_id)) >= 2:
            conn.commit()
            return "最多同时两条攻打订单"
        conn.execute(
            "INSERT INTO atk_order(user_id, city_id, uid, status, reason, card_max, name, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (user_id, city_id, uid, "pending", "", int(cards),
             _known_player_name(conn, uid, city_id), now, now))
        conn.commit()
        poke_attack(user_id)
        return ""
    finally:
        conn.close()


def modo_stands(country_id: int) -> list:
    """这个国家首都旁边挂着魔多军团的城。返回 [(落点, 驻地, 落点名)]，按驻地 id 排。"""
    country_id = int(country_id or 0)
    if not country_id:
        return []
    ensure_catalog()
    conn = connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT id, near_city FROM city WHERE name LIKE '%魔多军团%'"
        ).fetchall()
        stands = []
        for npc, near in rows:
            nids = _parse_near(near)
            if len(nids) != 1:
                continue
            home = conn.execute(
                "SELECT IFNULL(country_id,0), IFNULL(name,'') FROM city WHERE id=?",
                (nids[0],)).fetchone()
            if not home or int(home[0] or 0) != country_id:
                continue
            stands.append((int(nids[0]), int(npc), str(home[1] or "")))
    finally:
        conn.close()
    stands.sort(key=lambda item: item[1])
    return stands


def add_modo_order(user_id: int, cards, scheduled: bool = False) -> str:
    """提交一条刷摩多军团。按攻打号的国家打离自己最近的一座。成功返回空字符串。

    scheduled 是到点自动排的。不要求当时已经在保活，并在这一单结束后续领国家宝箱。
    """
    if "modo" in LOCKED_DAILY_KINDS:
        return RECOVERING_TEXT
    try:
        n = int(str(cards).strip())
    except (TypeError, ValueError, AttributeError):
        return "恢复卡数量要是数字"
    if n < 0 or n > 999:
        return "恢复卡数量要是 0 到 999"
    user_id = int(user_id)
    if shutdown_due(user_id):
        return "已定时关闭，不再执行任务"
    if not scheduled and not attack_in_keepalive(user_id):
        return "不在保活，下了订单游戏也登不进去"
    online = proc_online(user_id)
    if not online:
        skip_unfinished_auto(user_id)
    conn = connect()
    try:
        now = now_ts()
        conn.execute("BEGIN IMMEDIATE")
        who = conn.execute(
            "SELECT IFNULL(expires_at,'') FROM app_user WHERE id=?",
            (user_id,)).fetchone()
        if not who:
            conn.commit()
            return "没有这个登录账号"
        if account_expired(who[0]):
            conn.commit()
            return "账号已过期"
        dup = conn.execute(
            "SELECT id FROM atk_order WHERE user_id=? AND IFNULL(kind,'')='modo' "
            "AND status IN ('pending','running','blocked','wait') "
            "ORDER BY id DESC LIMIT 1",
            (user_id,)).fetchone()
        if dup:
            conn.execute(
                "UPDATE atk_order SET card_max=?, updated_at=? "
                "WHERE user_id=? AND IFNULL(kind,'')='modo' AND status='pending'",
                (n, now, user_id))
            conn.execute(
                "UPDATE app_user SET modo_cards=? WHERE id=?",
                (n, user_id))
            conn.commit()
            if scheduled:
                _mark_modo_chest(dup[0])
                mark_attack_resume(user_id)
            return ""
        if _attack_slots(_open_attack_rows(conn, user_id)) >= 2:
            conn.commit()
            return "最多同时两条攻打订单"
        cur = conn.execute(
            "INSERT INTO atk_order(user_id, city_id, uid, status, reason, card_max, kind, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (user_id, 0, "", "pending", "", n, "modo", now, now))
        conn.execute(
            "UPDATE app_user SET modo_cards=? WHERE id=?",
            (n, user_id))
        order_id = int(cur.lastrowid or 0)
        conn.commit()
    finally:
        conn.close()
    poke_attack(user_id)
    if scheduled and order_id:
        _mark_modo_chest(order_id)
        mark_attack_resume(user_id)
    return ""


def set_attack_cards(user_id: int, cards) -> str:
    """这一单最多用几张恢复卡。成功返回空字符串。"""
    try:
        n = int(str(cards).strip())
    except (TypeError, ValueError, AttributeError):
        return "恢复卡数量要是数字"
    if n < 0 or n > 999:
        return "恢复卡数量要是 0 到 999"
    conn = connect()
    try:
        conn.execute(
            "UPDATE app_user SET card_max=? WHERE id=?",
            (n, int(user_id)))
        conn.commit()
    finally:
        conn.close()
    return ""


def set_away_morale(user_id: int, value) -> str:
    """城外士气低于这个数就开一张恢复卡。0 表示不补。成功返回空字符串。"""
    n, why = _parse_away_morale(value)
    if why:
        return why
    conn = connect()
    try:
        conn.execute(
            "UPDATE app_user SET away_morale=? WHERE id=?",
            (n, int(user_id)))
        conn.commit()
    finally:
        conn.close()
    return ""


def set_attack_hold(user_id: int, minutes) -> str:
    """挂机保活分钟。0 表示打完就断开。成功返回空字符串。"""
    try:
        n = int(str(minutes).strip())
    except (TypeError, ValueError, AttributeError):
        return "挂机保活要是分钟数"
    if n < 0 or n > 1440:
        return "挂机保活要是 0 到 1440 分钟"
    conn = connect()
    try:
        conn.execute(
            "UPDATE app_user SET hold_min=? WHERE id=?",
            (n, int(user_id)))
        conn.commit()
    finally:
        conn.close()
    poke_attack(user_id)
    return ""


def set_hold_all(user_id: int, on) -> str:
    """全天候挂机。关掉时这次保活也停。下线用定时关闭。"""
    user_id = int(user_id)
    flag = 1 if on else 0
    conn = connect()
    try:
        row = conn.execute(
            "SELECT id FROM app_user WHERE id=?", (user_id,)).fetchone()
        if not row:
            return "没有这个账号"
        conn.execute(
            "UPDATE app_user SET hold_all=? WHERE id=?",
            (flag, user_id))
        conn.commit()
    finally:
        conn.close()
    if not flag:
        _delete_signal(_mark_name("hold", user_id))
    poke_attack(user_id)
    return ""


def _shutdown_text(raw) -> str:
    """北京时间，精确到分钟。空字符串表示不关。"""
    text = str(raw or "").strip().replace("T", " ")
    if not text:
        return ""
    text = text[:16]
    try:
        datetime.strptime(text, "%Y-%m-%d %H:%M")
    except ValueError:
        raise ValueError("定时关闭写成 2026-10-08 18:00 这样，留空则不关") from None
    return text


def shutdown_at(user_id: int, conn=None) -> str:
    """这个登录账号的定时关闭。空字符串表示没配，到点也不会关。"""
    user_id = int(user_id or 0)
    if not user_id:
        return ""
    own = conn is None
    if own:
        conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT IFNULL(off_at,'') FROM app_user WHERE id=?",
            (user_id,)).fetchone()
    finally:
        if own:
            conn.close()
    return str(row[0] or "").strip() if row else ""


def set_shutdown_at(user_id: int, raw) -> str:
    """记下这个登录账号什么时候下线。空的表示取消。成功返回空字符串。"""
    try:
        at = _shutdown_text(raw)
    except ValueError as exc:
        return str(exc)
    conn = connect()
    try:
        cur = conn.execute(
            "UPDATE app_user SET off_at=? WHERE id=?",
            (at, int(user_id)))
        conn.commit()
        if cur.rowcount != 1:
            return "没有这个账号"
    finally:
        conn.close()
    poke_attack(user_id)
    return ""


def close_attack_now(user_id: int) -> str:
    """马上按定时关闭下线。更新后也不会再拉起。成功返回空字符串。"""
    user_id = int(user_id or 0)
    if user_id <= 0:
        return "没有这个账号"
    if not attack_qq_of(user_id):
        return "这个登录账号还没有攻打 QQ"
    at = beijing_now().strftime("%Y-%m-%d %H:%M")
    why = set_shutdown_at(user_id, at)
    if why:
        return why
    shelve_shutdown_work([user_id])
    log.info("登录账号 %s 关闭攻打号，等同定时关闭 %s", username_of(user_id), at)
    return ""


def shutdown_due(user_id=None, conn=None) -> bool:
    """这个账号配了定时关闭，而且北京时间已经到了。没配就是假。"""
    if user_id is None:
        user_id = attack_context_user()
    at = shutdown_at(user_id, conn=conn)
    if not at:
        return False
    return at <= beijing_now().strftime("%Y-%m-%d %H:%M")


def executable_users(ids=None) -> list:
    """还要执行任务的登录账号。定时关闭到点的不算。"""
    if ids is None:
        ids = attack_context_users()
    return [int(i) for i in ids if not shutdown_due(int(i))]


def shutdown_covers_context() -> bool:
    """这条攻打线程上的登录账号全都到了定时关闭。没人绑着不算。"""
    ids = attack_context_users()
    return bool(ids) and not executable_users(ids)


def shelve_shutdown_work(user_ids=None) -> None:
    """到点的账号正在做的订单和日常放回排队，先不再做。"""
    if user_ids is None:
        ids = [uid for uid in attack_context_users() if shutdown_due(uid)]
    else:
        ids = [int(i) for i in user_ids if shutdown_due(int(i))]
    if not ids:
        return
    slot = ",".join("?" * len(ids))
    now = now_ts()
    conn = connect()
    try:
        running = conn.execute(
            "SELECT DISTINCT user_id FROM atk_order "
            "WHERE user_id IN (" + slot + ") AND status='running' AND IFNULL(auto,0)=0",
            tuple(ids)).fetchall()
        conn.execute(
            "UPDATE atk_order SET status='pending', reason='', updated_at=? "
            "WHERE user_id IN (" + slot + ") AND status='running'",
            (now, *ids))
        conn.execute(
            "UPDATE daily_job SET status='pending', updated_at=? "
            "WHERE user_id IN (" + slot + ") AND status='running'",
            (now, *ids))
        conn.commit()
    finally:
        conn.close()
    for (uid,) in running:
        mark_attack_resume(int(uid))
    for uid in ids:
        poke_attack(uid)


def shelve_due_accounts() -> None:
    """主进程巡视：已经到点的账号，把还在做的任务放回排队。"""
    conn = connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT id, IFNULL(off_at,'') FROM app_user "
            "WHERE IFNULL(off_at,'')!=''").fetchall()
    finally:
        conn.close()
    now = beijing_now().strftime("%Y-%m-%d %H:%M")
    due = [int(user_id) for user_id, at in rows if str(at or "") <= now]
    if due:
        shelve_shutdown_work(due)


def _hold_owner_and_text(raw: str):
    """挂机值是「登录账号|时间」。旧数据没有账号，只还给当时的攻打进程。"""
    text = str(raw or "").strip()
    if not text:
        return 0, ""
    if "|" in text:
        owner, when = text.split("|", 1)
        try:
            return int(owner), when.strip()
        except ValueError:
            return 0, ""
    return 0, text


def note_attack_hold(until_epoch: float) -> None:
    """记下这个攻打 QQ 的挂机保活到什么时候。重连时接着用，不重新计时。"""
    user_id = attack_context_user()
    if not user_id:
        return
    text = datetime.fromtimestamp(float(until_epoch), timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")
    _upsert_signal(_mark_name("hold", user_id), text)


def clear_attack_hold() -> None:
    user_id = attack_context_user()
    if not user_id:
        return
    _delete_signal(_mark_name("hold", user_id))


def attack_hold_left(user_id=None, conn=None):
    """这个登录账号的攻打 QQ 挂机还剩多少秒。没有这次挂机返回 None。"""
    if user_id is None:
        uid = attack_context_user()
    else:
        uid = int(user_id or 0)
    if not uid or shutdown_due(uid, conn=conn):
        return None
    raw = _signal_value(_mark_name("hold", uid, conn=conn), conn=conn)
    if not raw:
        owner, raw = _hold_owner_and_text(_signal_value("hold", conn=conn))
        if not raw:
            return None
        if owner and owner != uid:
            return None
        if not owner:
            return None
    try:
        dt = datetime.strptime(raw, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return int((dt - datetime.now(timezone.utc)).total_seconds())


def attack_hold_minutes() -> int:
    """这条攻打线程挂机多久。同一个 QQ 上几个账号都设了，取最长的。"""
    ids = executable_users()
    if not ids:
        return 0
    slot = ",".join("?" * len(ids))
    conn = connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT IFNULL(hold_min,0), IFNULL(tier,'初级'), IFNULL(expires_at,'') "
            f"FROM app_user WHERE id IN ({slot})",
            tuple(ids)).fetchall()
    finally:
        conn.close()
    best = 0
    for hold_min, tier, expires in rows:
        if attack_tier(tier) and not account_expired(expires):
            best = max(best, int(hold_min or 0))
    return best


def attack_hold_always(user_id=None, conn=None) -> bool:
    """这个账号开了全天候挂机。初级和过期账号不算。
    没指定账号时，同一个攻打 QQ 上有一个开了就算。"""
    if user_id is None:
        return any(attack_hold_always(uid) for uid in attack_context_users())
    user_id = int(user_id or 0)
    if not user_id or shutdown_due(user_id, conn=conn):
        return False
    own = conn is None
    if own:
        conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT IFNULL(hold_all,0), IFNULL(tier,'初级'), IFNULL(expires_at,'') "
            "FROM app_user WHERE id=?",
            (user_id,)).fetchone()
    finally:
        if own:
            conn.close()
    if not row or not int(row[0] or 0):
        return False
    return bool(attack_tier(row[1]) and not account_expired(row[2]))


def attack_hold_on(user_id=None) -> bool:
    """还要挂着：这次保活没到点，或者开了全天候。定时关闭到点的账号不再挂。"""
    if user_id is None and shutdown_covers_context():
        return False
    if user_id is not None and shutdown_due(user_id):
        return False
    if (attack_hold_left(user_id) or 0) > 0:
        return True
    return attack_hold_always(user_id)


def username_of(user_id: int) -> str:
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT username FROM app_user WHERE id=?",
            (int(user_id),)).fetchone()
        return str(row[0] or "") if row else ""
    finally:
        conn.close()


def user_id_by_name(username: str) -> int:
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT id FROM app_user WHERE username=?",
            (str(username or "").strip(),)).fetchone()
        return int(row[0]) if row else 0
    finally:
        conn.close()


def _forget_page_names(conn) -> None:
    """绑定只留 attack_qq。网页占位清掉；攻打号列里如果本来就是 QQ 号，搬到 attack_qq。"""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(app_user)")}
    if "attack_qq" not in cols:
        return
    if "attack_acct" in cols:
        conn.execute(
            "UPDATE app_user SET attack_qq=attack_acct "
            "WHERE IFNULL(attack_qq,'')='' AND attack_acct GLOB '[0-9]*' "
            "AND length(attack_acct) BETWEEN 5 AND 12")
        conn.execute("UPDATE app_user SET attack_acct=''")
    if "attack_qq_block" in cols:
        conn.execute(
            "UPDATE app_user SET attack_qq_block=0 "
            "WHERE IFNULL(attack_qq,'')='' AND IFNULL(attack_qq_block,0)!=0")
    row = conn.execute(
        "SELECT attack_qq FROM app_user WHERE IFNULL(attack_qq,'')!='' "
        "ORDER BY id LIMIT 1").fetchone()
    fail_cols = {r[1] for r in conn.execute("PRAGMA table_info(atk_fail)")}
    if "acct" not in fail_cols:
        return
    # 网页占位和空账号都要收成同一个攻打 QQ。同一个 uid 已经有目标行时，
    # 直接改名会撞上 PRIMARY KEY (acct, uid)，先删掉多余的占位。
    hold = ("acct='' OR acct='网页' OR "
            "(acct LIKE '网页-%' AND substr(acct, 4) GLOB '[0-9]*')")
    target = str(row[0]).strip() if row and str(row[0] or "").strip() else ""
    if target:
        conn.execute(
            f"DELETE FROM atk_fail WHERE ({hold}) AND uid IN "
            "(SELECT uid FROM atk_fail WHERE acct=?)",
            (target,))
    else:
        hold = ("acct='网页' OR "
                "(acct LIKE '网页-%' AND substr(acct, 4) GLOB '[0-9]*')")
        conn.execute(
            f"DELETE FROM atk_fail WHERE ({hold}) AND uid IN "
            "(SELECT uid FROM atk_fail WHERE acct='')")
    conn.execute(
        "DELETE FROM atk_fail WHERE rowid IN ("
        f" SELECT rowid FROM atk_fail WHERE ({hold}) AND rowid NOT IN ("
        f"  SELECT MIN(rowid) FROM atk_fail WHERE ({hold}) GROUP BY uid))")
    if target:
        conn.execute(f"UPDATE atk_fail SET acct=? WHERE {hold}", (target,))
    else:
        conn.execute(f"UPDATE atk_fail SET acct='' WHERE {hold}")


def _ensure_attack_qq_map(conn) -> None:
    """一个登录账号只留一个攻打 QQ。同一个 QQ 可以绑在多个登录账号上。

    以前建过唯一索引的库，启动时拆掉，否则第二个账号写不进去。
    """
    conn.execute("DROP INDEX IF EXISTS app_user_attack_qq")


def bound_attack_qq() -> tuple:
    """最早记下的一条登录账号和攻打 QQ 的映射。没有则是 (0, '', '')。"""
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT id, username, attack_qq FROM app_user "
            "WHERE IFNULL(attack_qq,'')!='' ORDER BY id LIMIT 1").fetchone()
        if not row:
            return 0, "", ""
        return int(row[0]), str(row[1] or ""), str(row[2] or "").strip()
    finally:
        conn.close()


def users_bound_to_qq(uin: str) -> list:
    """这个攻打 QQ 绑着的登录账号，按 id 排。"""
    uin = str(uin or "").strip()
    if not uin:
        return []
    conn = connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT id FROM app_user WHERE attack_qq=? ORDER BY id",
            (uin,)).fetchall()
    finally:
        conn.close()
    return [int(row[0]) for row in rows]


def attack_qq_has_admin(uin: str) -> bool:
    """绑着这个攻打 QQ 的登录账号里，有没有管理员。"""
    uin = str(uin or "").strip()
    if not uin:
        return False
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT 1 FROM app_user WHERE attack_qq=? AND IFNULL(admin,0)=1 LIMIT 1",
            (uin,)).fetchone()
        return row is not None
    finally:
        conn.close()


def attack_qq_owner(uin: str) -> tuple:
    """这个攻打 QQ 最早绑上的登录账号。没有则是 (0, '')。线程启动用它。"""
    uin = str(uin or "").strip()
    if not uin:
        return 0, ""
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT id, username FROM app_user WHERE attack_qq=? ORDER BY id LIMIT 1",
            (uin,)).fetchone()
        if not row:
            return 0, ""
        return int(row[0]), str(row[1] or "")
    finally:
        conn.close()


def mapped_attack_user_ids() -> list:
    """已经有攻打 QQ 映射的登录账号，按 id 排。"""
    conn = connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT id FROM app_user WHERE IFNULL(attack_qq,'')!='' ORDER BY id"
        ).fetchall()
    finally:
        conn.close()
    return [int(row[0]) for row in rows]


QQ_MISMATCH = "扫码的 QQ 和绑定的不一致，已暂停"


def attack_qq_of(user_id: int, conn=None) -> str:
    own = conn is None
    if own:
        conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT IFNULL(attack_qq,'') FROM app_user WHERE id=?",
            (int(user_id),)).fetchone()
        return str(row[0] or "").strip() if row else ""
    finally:
        if own:
            conn.close()


def attack_qq_blocked(user_id: int, conn=None) -> bool:
    """这个登录账号已经绑了攻打 QQ，但上次核对没对上。还没绑过的不算。"""
    user_id = int(user_id or 0)
    if not user_id:
        return False
    own = conn is None
    if own:
        conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT IFNULL(attack_qq,''), IFNULL(attack_qq_block,0) FROM app_user WHERE id=?",
            (user_id,)).fetchone()
        return bool(row and str(row[0] or "").strip() and int(row[1] or 0))
    finally:
        if own:
            conn.close()


def _move_user_mark(conn, user_id: int, uin: str, kind: str) -> None:
    """绑上 QQ 之前，状态记在登录账号上。页面之后按 QQ 号读，这一份要跟着过去。"""
    src = f"{kind}:user:{int(user_id)}"
    dst = f"{kind}:{uin}"
    old = conn.execute(
        "SELECT value, at FROM atk_signal WHERE name=?", (src,)).fetchone()
    if not old:
        return
    value = old[0]
    if kind == "proc":
        data = _proc_payload(value)
        if data:
            data["user"] = int(user_id)
            data["acct"] = uin
            value = json.dumps(data, ensure_ascii=False)
    new = conn.execute(
        "SELECT at FROM atk_signal WHERE name=?", (dst,)).fetchone()
    if not new:
        conn.execute(
            "INSERT INTO atk_signal(name, value, at) VALUES (?,?,?)",
            (dst, value, old[1]))
    elif str(old[1] or "") >= str(new[0] or ""):
        conn.execute(
            "UPDATE atk_signal SET value=?, at=? WHERE name=?",
            (value, old[1], dst))
    conn.execute("DELETE FROM atk_signal WHERE name=?", (src,))


def confirm_attack_qq(user_id: int, uin: str) -> bool:
    """第一次扫码登录的 QQ 绑到这个登录账号。之后只核对这一次。
    对上返回 True。对不上就暂停这个账号的攻打，返回 False。"""
    user_id = int(user_id or 0)
    uin = str(uin or "").strip()
    if not user_id or not uin.isdigit():
        return True
    conn = connect()
    try:
        row = conn.execute(
            "SELECT IFNULL(attack_qq,''), IFNULL(attack_qq_block,0), username "
            "FROM app_user WHERE id=?",
            (user_id,)).fetchone()
        if not row:
            return True
        bound = str(row[0] or "").strip()
        blocked = int(row[1] or 0)
        who = str(row[2] or "")
        if not bound:
            cur = conn.execute(
                "UPDATE app_user SET attack_qq=?, attack_acct='', attack_qq_block=0 "
                "WHERE id=? AND IFNULL(TRIM(attack_qq),'')=''",
                (uin, user_id))
            if cur.rowcount == 1:
                for kind in ("proc", "hold", "login", "pause", "move"):
                    _move_user_mark(conn, user_id, uin, kind)
                conn.commit()
                log.info("登录账号 %s 第一次扫码，绑定攻打 QQ %s", who, uin)
                return True
            again = conn.execute(
                "SELECT IFNULL(attack_qq,'') FROM app_user WHERE id=?",
                (user_id,)).fetchone()
            bound = str(again[0] or "").strip() if again else ""
            if not bound:
                conn.rollback()
                return False
        if bound == uin:
            if blocked:
                conn.execute(
                    "UPDATE app_user SET attack_qq_block=0 WHERE id=?",
                    (user_id,))
                conn.commit()
                log.info("登录账号 %s 的攻打 QQ %s 已对上，暂停解开", who, uin)
            else:
                log.info("登录账号 %s 的攻打 QQ %s 核对通过", who, uin)
            if attack_paused(user_id):
                set_attack_paused(False, user_id)
            return True
        conn.execute(
            "UPDATE app_user SET attack_qq_block=1 WHERE id=?",
            (user_id,))
        conn.commit()
    finally:
        conn.close()
    log.error("登录账号 %s 绑定的攻打 QQ 是 %s，这次登录的是 %s，已暂停",
              who, bound, uin)
    set_attack_paused(True, user_id)
    return False


def bind_attack_account(user_id: int, account: str) -> str:
    """把攻打 QQ 绑到这个登录账号。一个账号只能有一个 QQ，同一个 QQ 可以绑多个账号。成功返回空字符串。"""
    account = str(account or "").strip()
    user_id = int(user_id)
    if not account.isdigit() or not 5 <= len(account) <= 12:
        return "攻打号就是 QQ 号，要写成 5 到 12 位数字"
    conn = connect()
    try:
        mine = conn.execute(
            "SELECT IFNULL(attack_qq,'') FROM app_user WHERE id=?",
            (user_id,)).fetchone()
        if not mine:
            return "没有这个账号"
        current = str(mine[0] or "").strip()
        if current and current != account:
            return f"这个登录账号已经绑定了攻打 QQ「{current}」"
        conn.execute(
            "UPDATE app_user SET attack_qq=?, attack_acct='', attack_qq_block=0 WHERE id=?",
            (account, user_id))
        conn.commit()
    finally:
        conn.close()
    return ""


_ATTACK_MARKS = ("proc", "hold", "login", "pause", "move", "hereask", "equipask", "campask", "strikeask", "eggask", "pageqr", "qrpath", "resume")


def clear_attack_binding(user_id: int) -> str:
    """解开这个登录账号的攻打 QQ。成功返回空字符串。

    未完成的攻打订单和日常记为失败，避免下一个号接着打。
    别的账号还绑着同一个 QQ 时，票据和那份攻打状态留着。
    """
    user_id = int(user_id)
    conn = connect()
    try:
        row = conn.execute(
            "SELECT IFNULL(attack_qq,'') FROM app_user WHERE id=?",
            (user_id,)).fetchone()
        if not row:
            return "没有这个账号"
        uin = str(row[0] or "").strip()
        others = 0
        if uin:
            others = int(conn.execute(
                "SELECT COUNT(*) FROM app_user WHERE attack_qq=? AND id!=?",
                (uin, user_id)).fetchone()[0] or 0)
        now = now_ts()
        conn.execute(
            "UPDATE app_user SET attack_qq='', attack_acct='', attack_qq_block=0 WHERE id=?",
            (user_id,))
        names = [f"{kind}:user:{user_id}" for kind in _ATTACK_MARKS]
        names.append(f"pagelogin-{user_id}")
        if uin and not others:
            names.extend(f"{kind}:{uin}" for kind in _ATTACK_MARKS)
        slot = ",".join("?" * len(names))
        conn.execute(
            f"DELETE FROM atk_signal WHERE name IN ({slot})", tuple(names))
        conn.execute(
            "UPDATE atk_signal SET value='0' WHERE name='login_for' AND value=?",
            (str(user_id),))
        conn.execute(
            "UPDATE atk_order SET status='failed', reason=?, updated_at=? "
            "WHERE user_id=? AND status IN ('pending','running','blocked','wait')",
            ("已解除攻打 QQ 绑定", now, user_id))
        conn.execute(
            "UPDATE daily_job SET status='failed', detail=?, updated_at=? "
            "WHERE user_id=? AND status IN ('pending','running')",
            ("已解除攻打 QQ 绑定", now, user_id))
        conn.commit()
    finally:
        conn.close()
    _drop_attack_files(user_id, uin if uin and not others else "")
    log.info("登录账号 %s 的攻打 QQ 已解开%s",
             username_of(user_id), f"，{uin}" if uin else "")
    return ""


def _drop_attack_files(user_id: int, uin: str) -> None:
    """删这个账号自己的登录图。uin 有值才删这份攻打票据。"""
    paths = [
        user_path(f"accounts/attack-{int(user_id)}.json"),
        user_path(f"accounts/page-login-{int(user_id)}.json"),
    ]
    if uin:
        paths.append(user_path(f"accounts/qq-{uin}.json"))
    for path in paths:
        for extra in (path, (path[:-5] + ".qrcode.png" if path.endswith(".json") else path),
                      path + ".lock"):
            try:
                Path(extra).unlink()
            except OSError:
                pass


def set_retreat(user_id: int, mode, hops, city_id, on_fail=None, clear=False) -> str:
    """打完后退。hops 是朝一座城退几座，city 是退进指定城。两种不能同时用。

    clear 为真时写清城自己的后退，不改自动锁敌那一套。
    """
    mode = str(mode or "").strip()
    if mode not in ("off", "hops", "city"):
        return "后退策略要选不后退、后退几座城或退到指定城市"
    try:
        n = int(str(hops).strip())
    except (TypeError, ValueError, AttributeError):
        return "后退座数要是数字"
    if n < 1 or n > 20:
        return "后退座数要是 1 到 20"
    try:
        cid = int(str(city_id if city_id is not None else "0").strip() or "0")
    except (TypeError, ValueError, AttributeError):
        return "城市不对"
    if cid < 0:
        return "城市不对"
    if mode == "city" and cid <= 0:
        return "要选退到哪座城"
    if cid > 0 and not city_name(cid):
        return "这座城不在目录里"
    if isinstance(on_fail, str):
        fail = 1 if on_fail.strip().lower() in ("1", "true", "on", "开") else 0
    else:
        fail = 1 if on_fail else 0
    if clear:
        fields = ("clear_retreat_mode", "clear_retreat_hops",
                  "clear_retreat_city", "clear_retreat_fail")
    else:
        fields = ("retreat_mode", "retreat_hops", "retreat_city", "retreat_fail")
    conn = connect()
    try:
        conn.execute(
            "UPDATE app_user SET " + ", ".join(name + "=?" for name in fields) +
            " WHERE id=?",
            (mode, n, cid, fail, int(user_id)))
        conn.commit()
    finally:
        conn.close()
    return ""


def retreat_settings(user_id: int = 0, clear=False) -> dict:
    """这个登录账号的打完后退。没填朝向时，后退几座城默认朝马奇诺。

    clear 为真时读清城自己的后退。没配或不是高级时是不后退。
    """
    if not user_id:
        user_id = attack_context_user()
    default_mode = "off" if clear else "hops"
    mode, hops, city_id, on_fail = default_mode, 3, 0, False
    if clear and not high_tier(_stored_tier(user_id)) and not desk_strategy_on(user_id):
        return {"mode": "off", "hops": hops, "city_id": 0, "name": "", "on_fail": False}
    if user_id:
        conn = connect(readonly=True)
        try:
            if clear:
                picked = ("IFNULL(clear_retreat_mode,'off'), IFNULL(clear_retreat_hops,3), "
                          "IFNULL(clear_retreat_city,0), IFNULL(clear_retreat_fail,0)")
            else:
                picked = ("IFNULL(retreat_mode,'hops'), IFNULL(retreat_hops,3), "
                          "IFNULL(retreat_city,0), IFNULL(retreat_fail,0)")
            row = conn.execute(
                "SELECT " + picked + " FROM app_user WHERE id=?",
                (int(user_id),)).fetchone()
        finally:
            conn.close()
        if row:
            mode = str(row[0] or default_mode)
            hops = int(row[1] or 3)
            city_id = int(row[2] or 0)
            on_fail = bool(row[3])
    if mode not in ("off", "hops", "city"):
        mode = default_mode
    if hops < 1:
        hops = 3
    name = ""
    if mode == "hops" and city_id <= 0:
        name = "马奇诺"
        city_id = city_id_named(name)
    elif city_id > 0:
        name = city_name(city_id) or str(city_id)
    return {"mode": mode, "hops": hops, "city_id": city_id, "name": name,
            "on_fail": on_fail}


def set_lock_cards(user_id: int, cards) -> str:
    """自动锁敌每小时最多开几张恢复卡。成功返回空字符串。"""
    try:
        n = int(str(cards).strip())
    except (TypeError, ValueError, AttributeError):
        return "锁敌恢复卡数量要是数字"
    if n < 0 or n > 99:
        return "锁敌恢复卡数量要是 0 到 99"
    conn = connect()
    try:
        conn.execute(
            "UPDATE app_user SET lock_cards=? WHERE id=?",
            (n, int(user_id)))
        conn.commit()
    finally:
        conn.close()
    return ""


def lock_card_limit(user_id: int = 0) -> int:
    """这个账号自动锁敌每小时的恢复卡上限。没填过是 3。"""
    if not user_id:
        user_id = attack_context_user()
    n = 3
    if user_id:
        conn = connect(readonly=True)
        try:
            row = conn.execute(
                "SELECT IFNULL(lock_cards,3) FROM app_user WHERE id=?",
                (int(user_id),)).fetchone()
        finally:
            conn.close()
        if row and row[0] is not None:
            n = int(row[0])
    if n < 0:
        return 3
    return n


def _lock_card_cutoff() -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _storm_day_cutoff() -> str:
    """今天北京时间 0 点，写成库存用的 UTC。过了 0 点，昨天的拒绝不再计入。"""
    start = beijing_now().replace(hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def lock_cards_used(user_id: int = 0) -> int:
    """最近 1 小时里，自动锁敌已经开掉几张恢复卡。"""
    user_id = int(user_id or attack_context_user() or 0)
    if not user_id:
        return 0
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT COUNT(*) FROM lock_card_use WHERE user_id=? AND at>=?",
            (user_id, _lock_card_cutoff())).fetchone()
        return int(row[0] or 0) if row else 0
    finally:
        conn.close()


def lock_card_block(user_id: int = 0) -> str:
    """这一小时锁敌还能不能再开一张。能开返回空字符串。"""
    user_id = int(user_id or attack_context_user() or 0)
    limit = lock_card_limit(user_id)
    used = lock_cards_used(user_id)
    if used >= limit:
        return f"1小时内锁敌最多开 {limit} 张恢复卡，这一小时已经用满"
    return ""


def note_lock_card(user_id: int = 0) -> None:
    """记下自动锁敌刚开掉的一张恢复卡。写库失败不影响已经发出的那张。"""
    user_id = int(user_id or attack_context_user() or 0)
    if not user_id:
        return
    try:
        conn = connect()
    except sqlite3.Error:
        return
    try:
        conn.execute(
            "INSERT INTO lock_card_use(user_id, at) VALUES (?,?)",
            (user_id, now_ts()))
        conn.execute(
            "DELETE FROM lock_card_use WHERE user_id=? AND at<?",
            (user_id, _lock_card_cutoff()))
        conn.commit()
    except sqlite3.Error:
        return
    finally:
        conn.close()


def begin_lock_cards() -> None:
    """这一单是自动锁敌。接下来开的恢复卡算进每小时上限。"""
    _attack_local.lock_cards = True


def end_lock_cards() -> None:
    """这一单结束。之后开的恢复卡不再算进锁敌上限。"""
    _attack_local.lock_cards = False


def lock_cards_active() -> bool:
    return bool(getattr(_attack_local, "lock_cards", False))


def set_storm_cap(user_id: int, cap) -> str:
    """这个登录账号每天最多自动拒绝几次超级强攻。空着和 0 都不拒绝。

    只有管理员填了大于 0 的次数，这个账号才会自动拒绝。
    次数按北京时间自然日计算，过了 0 点从 0 再计。成功返回空字符串。
    """
    user_id = int(user_id or 0)
    if user_id <= 0:
        return "没有这个账号"
    if cap is None or (isinstance(cap, str) and not cap.strip()):
        value = None
    else:
        try:
            value = int(str(cap).strip())
        except (TypeError, ValueError):
            return "拒绝次数要是整数"
        if value < 0 or value > 1000000:
            return "拒绝次数要在 0 到 1000000 之间"
    conn = connect()
    try:
        cur = conn.execute(
            "UPDATE app_user SET storm_cap=? WHERE id=?", (value, user_id))
        conn.commit()
        if cur.rowcount != 1:
            return "没有这个账号"
    finally:
        conn.close()
    if value is None:
        log.info("登录账号 %s 的超级强攻不自动拒绝", username_of(user_id))
    else:
        log.info("登录账号 %s 的超级强攻最多拒绝 %s 次", username_of(user_id), value)
    return ""


def storm_subject(user_id: int = 0, qq: str = "") -> int:
    """这次拒绝记在哪个登录账号上。没绑到账号返回 0。"""
    ids = storm_accounts(user_id, qq)
    user_id = int(user_id or 0)
    if user_id and user_id in ids:
        return user_id
    return int(ids[0] if ids else 0)


def storm_accounts(user_id: int = 0, qq: str = "") -> list:
    """这条连接要遵守哪些登录账号的拒绝上限。同一个攻打 QQ 上的都算。"""
    qq = str(qq or "").strip() or attack_context_qq()
    ids = users_bound_to_qq(qq) if qq else []
    user_id = int(user_id or 0)
    if not user_id:
        user_id = int(attack_context_user() or 0)
    if user_id and user_id not in ids:
        ids.insert(0, user_id)
    return ids


def reserve_storm_reject(user_id: int, day: str = "", qq: str = "") -> str:
    """占用今天的一次拒绝额度。空字符串表示可以发拒绝包。

    次数按北京时间自然日计算。storm_day 不是今天时，这次从 1 重新计。
    没填上限、上限是 0，或没绑到登录账号时，这次不拒绝。
    同一个攻打 QQ 上只要有一个登录账号把上限填成 0，这条连接就不拒绝。
    """
    day = str(day or beijing_day())
    qq = str(qq or "").strip()
    ids = storm_accounts(user_id, qq)
    if not ids:
        log.info("超级强攻拒绝没对上登录账号，这次不拒绝")
        return "超级强攻拒绝没对上登录账号，这次不拒绝"
    primary = storm_subject(user_id, qq)
    conn = connect()
    try:
        marks = ",".join("?" * len(ids))
        rows = conn.execute(
            "SELECT id, IFNULL(username,''), storm_cap FROM app_user "
            f"WHERE id IN ({marks})",
            ids).fetchall()
        for _uid, name, cap in rows:
            if cap is None or int(cap) > 0:
                continue
            who = str(name or _uid)
            return f"登录账号 {who} 的超级强攻拒绝上限是 0，这次不拒绝"
        cur = conn.execute(
            "UPDATE app_user SET "
            "storm_used=CASE WHEN IFNULL(storm_day,'')!=? THEN 1 "
            "ELSE IFNULL(storm_used,0)+1 END, storm_day=? "
            "WHERE id=? AND IFNULL(storm_cap,0)>0 AND "
            "CASE WHEN IFNULL(storm_day,'')!=? THEN 0 "
            "ELSE IFNULL(storm_used,0) END < storm_cap",
            (day, day, primary, day))
        conn.commit()
        if cur.rowcount == 1:
            return ""
        row = conn.execute(
            "SELECT storm_cap, IFNULL(storm_used,0), IFNULL(storm_day,''), "
            "IFNULL(username,'') FROM app_user WHERE id=?",
            (primary,)).fetchone()
    finally:
        conn.close()
    if not row or row[0] is None or int(row[0]) <= 0:
        who = str((row[3] if row else "") or primary)
        return f"登录账号 {who} 没有开启超级强攻拒绝"
    used = int(row[1] or 0) if str(row[2] or "") == day else 0
    return f"超级强攻今日已拒绝 {used} 次，达到上限 {int(row[0])}，这次不拒绝"


def release_storm_reject(user_id: int, day: str = "") -> None:
    """拒绝包没发出去，把刚占用的这一天的一次还回去。"""
    user_id = int(user_id or 0)
    if not user_id:
        return
    day = str(day or beijing_day())
    try:
        conn = connect()
    except sqlite3.Error:
        return
    try:
        conn.execute(
            "UPDATE app_user SET storm_used=MAX(IFNULL(storm_used,0)-1, 0) "
            "WHERE id=? AND IFNULL(storm_day,'')=?",
            (user_id, day))
        conn.commit()
    except sqlite3.Error:
        return
    finally:
        conn.close()


def note_storm_reject(name: str, user_id: int = 0, qq: str = "") -> None:
    """记下一次已经发出去的超级强攻拒绝。没绑到登录账号的不进页面。"""
    name = " ".join(str(name or "").split()).strip() or "未知玩家"
    if len(name) > 32:
        name = name[:32]
    user_id = storm_subject(user_id, qq)
    if not user_id:
        log.info("超级强攻已拒绝（%s），这个号没绑登录账号，页面上看不到", name)
        return
    try:
        conn = connect()
    except sqlite3.Error:
        return
    try:
        conn.execute(
            "INSERT INTO storm_reject(user_id, name, at) VALUES (?,?,?)",
            (user_id, name, now_ts()))
        conn.execute(
            "DELETE FROM storm_reject WHERE user_id=? AND at<?",
            (user_id, _storm_day_cutoff()))
        conn.commit()
    except sqlite3.Error:
        return
    finally:
        conn.close()


def list_storm_rejects(user_id: int) -> list:
    """这个登录账号今天拒绝的超级强攻。北京时间 0 点起算，新的在前。"""
    user_id = int(user_id or 0)
    if not user_id:
        return []
    conn = connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT name, at FROM storm_reject WHERE user_id=? AND at>=? "
            "ORDER BY at DESC, id DESC LIMIT 20",
            (user_id, _storm_day_cutoff())).fetchall()
    finally:
        conn.close()
    return [{"name": str(name or ""), "at": beijing_ts(at)} for name, at in rows]


def storm_rejects_day(user_id: int) -> int:
    """这个登录账号今天拒绝的超级强攻次数。北京时间 0 点起算。"""
    user_id = int(user_id or 0)
    if not user_id:
        return 0
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT COUNT(*) FROM storm_reject WHERE user_id=? AND at>=?",
            (user_id, _storm_day_cutoff())).fetchone()
    finally:
        conn.close()
    return int(row[0] or 0) if row else 0


def _parse_ap_card_line(value):
    """士气高于这个数，行动力不够时优先用行动力恢复卡。"""
    if value is None or str(value).strip() == "":
        return None, "行动力恢复卡要填士气"
    try:
        n = int(str(value).strip())
    except (TypeError, ValueError, AttributeError):
        return None, "行动力恢复卡的士气要是数字"
    if n < 0 or n > 1030:
        return None, "行动力恢复卡的士气要是 0 到 1030"
    return n, ""


def _parse_away_morale(value):
    """城外士气低于这个数就开一张恢复卡。0 表示不补。"""
    if value is None or str(value).strip() == "":
        return None, "城外补士气要填士气"
    try:
        n = int(str(value).strip())
    except (TypeError, ValueError, AttributeError):
        return None, "城外补士气要是数字"
    if n < 0 or n > 1030:
        return None, "城外补士气要是 0 到 1030"
    return n, ""


def set_clear_plan(user_id: int, mode, page_from, page_to, priority,
                   wait_min=0, scan_sec=0, retreat_mode="off", retreat_hops=3,
                   retreat_city=0, retreat_fail=False, away_morale=100,
                   prio_vip=False, prio_officer=False, officer_only=False,
                   ap_card_line=500) -> str:
    """清城高级配置。优先攻打默认先扫前 5 页，或一个页码范围。优先 UID 最多 50 个。

    wait_min 是空城后再打的分钟。0 表示空了就结束。
    scan_sec 不再使用，保存时记成 0。清城一次扫 10 页，扫完再分析。
    后退是清城自己的走法，不改自动锁敌。
    prio_vip、prio_officer 勾上后，留空 UID 的清城先打这类人。
    officer_only 勾上后，只打官员。这一页没有就翻下一页，直到这座城翻完。
    成功返回空字符串。
    """
    mode = str(mode or "head").strip()
    if mode not in ("head", "range"):
        return "优先扫页要选前5页或指定范围"
    try:
        start = int(str(page_from if page_from is not None else str(CLEAR_PRIO_PAGE_FROM)).strip() or str(CLEAR_PRIO_PAGE_FROM))
        end = int(str(page_to if page_to is not None else str(CLEAR_PRIO_PAGE_TO)).strip() or str(CLEAR_PRIO_PAGE_TO))
    except (TypeError, ValueError, AttributeError):
        return "页码要是数字"
    if mode == "range" and (start < 1 or end < start or end > 200):
        return "页码范围要是 1 到 200，结束不能小于开始"
    if start < 1 or end < start or end > 200:
        start, end = CLEAR_PRIO_PAGE_FROM, CLEAR_PRIO_PAGE_TO
    items = priority if isinstance(priority, list) else []
    if len(items) > 50:
        return "优先 UID 最多 50 个"
    rows = []
    seen = set()
    for seq, item in enumerate(items):
        if not isinstance(item, dict):
            return "优先 UID 格式不对"
        uid = str(item.get("uid") or "").strip()
        if not uid.isdigit() or len(uid) > 32:
            return "优先 UID 要是数字"
        if uid in seen:
            return "同一个 UID 只留一条"
        seen.add(uid)
        try:
            rank = int(str(item.get("rank") if item.get("rank") is not None else "1").strip() or "1")
        except (TypeError, ValueError, AttributeError):
            return "优先级要是数字"
        if rank < 1 or rank > 99:
            return "优先级要是 1 到 99"
        rows.append((uid, rank, seq))
    if wait_min is None or str(wait_min).strip() == "":
        wait = 0
    else:
        try:
            wait = int(str(wait_min).strip())
        except (TypeError, ValueError, AttributeError):
            return "空城周期要是分钟数"
    if wait < 0 or wait > 1440:
        return "空城周期要是 0 到 1440 分钟"
    scan = 0
    line, why = _parse_away_morale(away_morale)
    if why:
        return why
    ap_line, why = _parse_ap_card_line(ap_card_line)
    if why:
        return why
    flags = []
    for value in (prio_vip, prio_officer, officer_only):
        if isinstance(value, str):
            flags.append(1 if value.strip().lower() in ("1", "true", "on", "开") else 0)
        else:
            flags.append(1 if value else 0)
    vip_on, officer_on, only_on = flags
    why = set_retreat(
        user_id, retreat_mode, retreat_hops, retreat_city, retreat_fail, clear=True)
    if why:
        return why
    conn = connect()
    try:
        conn.execute(
            "UPDATE app_user SET clear_mode=?, clear_from=?, clear_to=?, "
            "clear_wait=?, clear_scan=?, away_morale=?, "
            "clear_prio_vip=?, clear_prio_officer=?, clear_officer_only=?, "
            "ap_card_line=? WHERE id=?",
            (mode, start, end, wait, scan, line, vip_on, officer_on, only_on,
             ap_line, int(user_id)))
        conn.execute("DELETE FROM clear_prio WHERE user_id=?", (int(user_id),))
        conn.executemany(
            "INSERT INTO clear_prio(user_id, uid, rank, seq) VALUES (?,?,?,?)",
            [(int(user_id), uid, rank, seq) for uid, rank, seq in rows])
        conn.commit()
    finally:
        conn.close()
    return ""


def clear_settings(user_id: int = 0) -> dict:
    """这个登录账号的优先扫页和优先 UID。名单按优先级、再按添加顺序。"""
    mode, start, end, wait, scan, away, ap_line = (
        "head", CLEAR_PRIO_PAGE_FROM, CLEAR_PRIO_PAGE_TO, 0, 0, 100, 500)
    back_mode, back_hops, back_city, back_fail = "off", 3, 0, False
    prio_vip, prio_officer, officer_only = False, False, False
    rows = []
    user_id = int(user_id or 0)
    if user_id:
        conn = connect(readonly=True)
        try:
            saved = conn.execute(
                "SELECT IFNULL(clear_mode,'head'), IFNULL(clear_from,1), IFNULL(clear_to,5), "
                "IFNULL(clear_wait,0), IFNULL(clear_scan,0), "
                "IFNULL(clear_retreat_mode,'off'), IFNULL(clear_retreat_hops,3), "
                "IFNULL(clear_retreat_city,0), IFNULL(clear_retreat_fail,0), "
                "IFNULL(away_morale,100), IFNULL(clear_prio_vip,0), "
                "IFNULL(clear_prio_officer,0), IFNULL(clear_officer_only,0), "
                "IFNULL(ap_card_line,500) "
                "FROM app_user WHERE id=?",
                (user_id,)).fetchone()
            if saved:
                mode = str(saved[0] or "head")
                start = int(saved[1] or 1)
                end = int(saved[2] or 5)
                wait = int(saved[3] or 0)
                scan = int(saved[4] or 0)
                back_mode = str(saved[5] or "off")
                back_hops = int(saved[6] or 3)
                back_city = int(saved[7] or 0)
                back_fail = bool(saved[8])
                away = int(saved[9] if saved[9] is not None else 100)
                prio_vip = bool(saved[10])
                prio_officer = bool(saved[11])
                officer_only = bool(saved[12])
                ap_line = int(saved[13] if saved[13] is not None else 500)
            rows = conn.execute(
                "SELECT uid, rank FROM clear_prio WHERE user_id=? ORDER BY rank, seq, uid",
                (user_id,)).fetchall()
        finally:
            conn.close()
    if mode not in ("head", "range"):
        mode = "head"
    if start < 1:
        start = 1
    if end < start:
        end = start
    if wait < 0 or wait > 1440:
        wait = 0
    if scan < 0 or scan > 300:
        scan = 0
    if away < 0 or away > 1030:
        away = 100
    if ap_line < 0 or ap_line > 1030:
        ap_line = 500
    if back_mode not in ("off", "hops", "city"):
        back_mode = "off"
    if back_hops < 1 or back_hops > 20:
        back_hops = 3
    return {
        "mode": mode,
        "page_from": start,
        "page_to": end,
        "wait_min": wait,
        "scan_sec": scan,
        "retreat_mode": back_mode,
        "retreat_hops": back_hops,
        "retreat_city": back_city,
        "retreat_fail": back_fail,
        "away_morale": away,
        "ap_card_line": ap_line,
        "prio_vip": prio_vip,
        "prio_officer": prio_officer,
        "officer_only": officer_only,
        "priority": [{"uid": str(uid), "rank": int(rank)} for uid, rank in rows],
    }


def away_card_line(user_id: int = 0) -> int:
    """城外士气低于这个数就开一张恢复卡。0 表示不补。

    这项在高级配置里改。不是高级时用 100。读库失败也用 100。
    """
    if not user_id:
        user_id = attack_context_user()
    user_id = int(user_id or 0)
    if not user_id or (not high_tier(_stored_tier(user_id)) and not desk_strategy_on(user_id)):
        return 100
    try:
        conn = connect(readonly=True)
        try:
            row = conn.execute(
                "SELECT IFNULL(away_morale,100) FROM app_user WHERE id=?",
                (user_id,)).fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return 100
    n = int(row[0] if row and row[0] is not None else 100)
    if n < 0 or n > 1030:
        return 100
    return n


def ap_card_line(user_id: int = 0) -> int:
    """行动力不够时，士气高于这个数优先用行动力恢复卡。默认 500。"""
    if not user_id:
        user_id = attack_context_user()
    user_id = int(user_id or 0)
    if not user_id:
        return 500
    try:
        conn = connect(readonly=True)
        try:
            row = conn.execute(
                "SELECT IFNULL(ap_card_line,500) FROM app_user WHERE id=?",
                (user_id,)).fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return 500
    n = int(row[0] if row and row[0] is not None else 500)
    if n < 0 or n > 1030:
        return 500
    return n


def desk_strategy_on(user_id: int = 0) -> bool:
    """能用国战组队、并且正在编队任务里的号，攻打策略按自己保存的来。"""
    user_id = int(user_id or 0)
    if user_id <= 0:
        return False
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT IFNULL(tier,'初级'), IFNULL(admin,0) FROM app_user WHERE id=?",
            (user_id,)).fetchone()
    finally:
        conn.close()
    if not row or not can_squad({"tier": row[0], "admin": bool(row[1])}):
        return False
    return bool(desk_driving() or squad_seat(user_id))


def _stored_tier(user_id: int) -> str:
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT IFNULL(tier,'初级') FROM app_user WHERE id=?",
            (int(user_id or 0),)).fetchone()
    finally:
        conn.close()
    return row[0] if row else "初级"


def clear_wait_minutes(user_id: int = 0) -> int:
    """空城后再打要等几分钟。0 表示空了就结束。中级不使用这项。"""
    if not user_id:
        user_id = attack_context_user()
    if not high_tier(_stored_tier(user_id)):
        return 0
    return int(clear_settings(user_id).get("wait_min") or 0)


def clear_retreat_on(user_id: int = 0) -> bool:
    """清城有没有配打完后退。不后退、以及中级，都不走。"""
    return retreat_settings(user_id, clear=True).get("mode") in ("hops", "city")


def schedule_empty_order(order_id: int, minutes: int, beats=None, stuck=False,
                         cleared=False, note="") -> bool:
    """同一条清城订单过这么多分钟再排队。已经不在打的返回 False。

    stuck 为真表示城里还留着打不过的人。cleared 为真表示这座城已经打完。
    两者都不是时，是这座城没人。note 是这一轮后退的说明，接到倒计时后面。
    """
    minutes = int(minutes or 0)
    if minutes <= 0:
        return False
    due = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    run_at = due.strftime("%Y-%m-%dT%H:%M:%SZ")
    if stuck:
        reason = f"还有打不过的人，{minutes} 分钟后再打 · {beijing_ts(run_at)}"
    elif cleared:
        reason = f"这座城打完了，{minutes} 分钟后再打 · {beijing_ts(run_at)}"
    else:
        reason = f"这座城是空的，{minutes} 分钟后再打 · {beijing_ts(run_at)}"
    extra = str(note or "").strip()
    if extra and extra not in reason:
        reason = f"{reason}。{extra}"
    conn = connect()
    try:
        if beats is None:
            cur = conn.execute(
                "UPDATE atk_order SET status='wait', reason=?, run_at=?, updated_at=? "
                "WHERE id=? AND status='running'",
                (reason, run_at, now_ts(), int(order_id)))
        else:
            cur = conn.execute(
                "UPDATE atk_order SET status='wait', reason=?, run_at=?, beats=?, updated_at=? "
                "WHERE id=? AND status='running'",
                (reason, run_at, int(beats), now_ts(), int(order_id)))
        conn.commit()
        return cur.rowcount == 1
    finally:
        conn.close()


def attack_wait_pending() -> bool:
    """这条线程还有没到点的清城再打。同一个攻打 QQ 上的账号都算。"""
    ids = attack_context_users()
    if not ids:
        return False
    slot = ",".join("?" * len(ids))
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            f"SELECT 1 FROM atk_order WHERE user_id IN ({slot}) AND status='wait' LIMIT 1",
            tuple(ids)).fetchone()
    finally:
        conn.close()
    return bool(row)


def release_due_waits() -> int:
    """到点的空城订单改回排队。还没到的不动。同一个攻打 QQ 上的账号都算。"""
    ids = attack_context_users()
    if not ids:
        return 0
    now = now_ts()
    slot = ",".join("?" * len(ids))
    conn = connect()
    try:
        cur = conn.execute(
            "UPDATE atk_order SET status='pending', reason='', updated_at=? "
            f"WHERE user_id IN ({slot}) AND status='wait' "
            "AND IFNULL(run_at,'')!='' AND run_at<=?",
            (now, *ids, now))
        conn.commit()
        n = int(cur.rowcount or 0)
        if n:
            who = "、".join(username_of(i) for i in ids)
            log.info("登录账号 %s 有 %d 条空城订单到点，改回排队", who, n)
        return n
    finally:
        conn.close()


def clear_fight_plan(user_id: int = 0) -> dict:
    """留给空 UID 的清城。pages 是优先攻打先扫的页，从 0 开始，含首尾。

    清城本身打完整座城，不被这段页数截住。priority 是 UID 到优先级。
    中级仍按前 5 页做优先先扫，不带优先名单。扫页一次 10 页，不再按秒冷却。
    """
    if not user_id:
        user_id = attack_context_user()
    head = (CLEAR_PRIO_PAGE_FROM - 1, CLEAR_PRIO_PAGE_TO - 1)
    if not high_tier(_stored_tier(user_id)) and not desk_strategy_on(user_id):
        return {"pages": head, "priority": {}, "scan_sec": 0,
                "prefer": {"vip": False, "officer": False, "only_officer": False}}
    saved = clear_settings(user_id)
    if saved["mode"] == "range":
        pages = (saved["page_from"] - 1, saved["page_to"] - 1)
    else:
        pages = head
    priority = {row["uid"]: int(row["rank"]) for row in saved["priority"]}
    return {"pages": pages, "priority": priority,
            "scan_sec": 0,
            "prefer": {
                "vip": bool(saved.get("prio_vip")),
                "officer": bool(saved.get("prio_officer")),
                "only_officer": bool(saved.get("officer_only")),
            }}


def set_member_watch(user_id: int, on: bool) -> str:
    """给这个登录账号打开或关掉监控敌人。管理员不用这一项也能用。成功返回空字符串。"""
    user_id = int(user_id or 0)
    if user_id <= 0:
        return "没有这个账号"
    conn = connect()
    try:
        cur = conn.execute(
            "UPDATE app_user SET watch_on=? WHERE id=?",
            (1 if on else 0, user_id))
        if cur.rowcount != 1:
            conn.commit()
            return "没有这个账号"
        conn.commit()
    finally:
        conn.close()
    return ""


def set_member_soul_token(user_id: int, on: bool) -> str:
    """给这个登录账号打开或关掉购买军魂领悟令。管理员不用这一项也能用。成功返回空字符串。"""
    user_id = int(user_id or 0)
    if user_id <= 0:
        return "没有这个账号"
    conn = connect()
    try:
        cur = conn.execute(
            "UPDATE app_user SET soul_token_on=? WHERE id=?",
            (1 if on else 0, user_id))
        if cur.rowcount != 1:
            conn.commit()
            return "没有这个账号"
        conn.commit()
    finally:
        conn.close()
    return ""


def set_auto_lock(user_id: int, on: bool) -> None:
    conn = connect()
    try:
        conn.execute(
            "UPDATE app_user SET auto_lock=? WHERE id=?",
            (1 if on else 0, int(user_id)))
        conn.commit()
    finally:
        conn.close()


def online_attack_busy(user_id: int, city_id: int, uid: str) -> bool:
    """这个人已经有一条还没打完的自动或手动订单。"""
    uid = str(uid or "").strip()
    if not uid:
        return False
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT 1 FROM atk_order WHERE user_id=? AND city_id=? AND uid=? "
            "AND status IN ('pending','running','blocked')",
            (int(user_id), int(city_id), uid)).fetchone()
        return row is not None
    finally:
        conn.close()


def _lock_gone_on(conn, user_id, city_id, uid) -> bool:
    """库里已经能确定这个人不在订单这座城。扫描还没改、看不出时返回 False。"""
    uid = str(uid or "").strip()
    if not uid:
        return False
    try:
        city_id = int(city_id)
    except (TypeError, ValueError):
        return False
    if city_id <= 0:
        return False
    if user_id:
        sub = conn.execute(
            "SELECT last_present FROM watch_sub "
            "WHERE user_id=? AND city_id=? AND uid=?",
            (int(user_id), city_id, uid)).fetchone()
        if sub is not None and sub[0] is not None and int(sub[0]) == 0:
            return True
    row = conn.execute(
        "SELECT city_id FROM player WHERE uid=? ORDER BY fetched_at DESC LIMIT 1",
        (uid,)).fetchone()
    return row is not None and int(row[0]) != city_id


def lock_target_info(city_id, uid) -> dict:
    """自动锁敌开打前看库。gone 为真就可以跳过；否则带着 page 去现场翻页。"""
    uid = str(uid or "").strip()
    out = {"gone": False, "page": 0, "morale": None}
    try:
        city_id = int(city_id or 0)
    except (TypeError, ValueError):
        return out
    if not uid or city_id <= 0:
        return out
    user_id = attack_context_user()
    try:
        conn = connect(readonly=True)
    except sqlite3.Error:
        return out
    try:
        if _lock_gone_on(conn, user_id, city_id, uid):
            out["gone"] = True
            return out
        row = conn.execute(
            "SELECT IFNULL(page,0), morale FROM player WHERE uid=? AND city_id=?",
            (uid, city_id)).fetchone()
        if row:
            out["page"] = int(row[0] or 0)
            out["morale"] = row[1]
        return out
    except sqlite3.Error:
        return out
    finally:
        conn.close()


def enqueue_online_attack(user_id: int, city_id: int, uid: str) -> str:
    """给这个订阅排一条自动攻打。排上返回空字符串，没排上返回原因。

    同一人还没打完就不再排。同一座城可以排多个。不同的城最多两座。
    没挂在游戏上就不排。
    """
    uid = str(uid or "").strip()
    if not uid:
        return "没有这个人"
    if shutdown_due(user_id):
        return "已定时关闭，不再执行任务"
    if not attack_in_keepalive(user_id):
        return "不在保活，下了订单游戏也登不进去"
    if online_attack_busy(user_id, city_id, uid):
        return "这个人已经有一条还没打完的订单"
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        why = _auto_enqueue_block(_open_attack_rows(conn, user_id), city_id)
        if why:
            conn.commit()
            if why == "最多同时两座城的索敌":
                log.info("登录账号 %s 的索敌已有两座城，城市 %s UID %s 先不排",
                         username_of(user_id), int(city_id), uid)
            return why
        if online_attack_busy(user_id, city_id, uid):
            conn.commit()
            return "这个人已经有一条还没打完的订单"
        saved = conn.execute(
            "SELECT IFNULL(card_max,100) FROM app_user WHERE id=?",
            (int(user_id),)).fetchone()
        cards = int(saved[0]) if saved else 100
        now = now_ts()
        conn.execute(
            "INSERT INTO atk_order(user_id, city_id, uid, status, reason, auto, card_max, name, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (int(user_id), int(city_id), uid, "pending", "", 1, cards,
             _known_player_name(conn, uid, city_id), now, now))
        conn.commit()
        poke_attack(user_id)
        return ""
    finally:
        conn.close()


def mark_lock_sent(user_id: int, city_id: int, uid: str) -> None:
    """这一次人在城里，攻打已经排过，扫描不要重复排。"""
    conn = connect()
    try:
        conn.execute(
            "UPDATE watch_sub SET lock_sent=1 WHERE user_id=? AND city_id=? AND uid=?",
            (int(user_id), int(city_id), str(uid or "").strip()))
        conn.commit()
    finally:
        conn.close()


def queue_present_locks(user_id: int) -> int:
    """自动锁敌刚打开。已经在城里、这轮还没排过的订阅，各排一条。"""
    conn = connect()
    try:
        user = conn.execute(
            "SELECT IFNULL(tier,'初级'), IFNULL(expires_at,'') FROM app_user WHERE id=?",
            (int(user_id),)).fetchone()
        if not user or not high_tier(user[0]) or account_expired(user[1]):
            return 0
        rows = conn.execute(
            "SELECT city_id, uid FROM watch_sub "
            "WHERE user_id=? AND last_present=1 AND IFNULL(lock_sent,0)=0 "
            "AND IFNULL(lock_skip,0)=0",
            (int(user_id),)).fetchall()
    finally:
        conn.close()
    n = 0
    for city_id, uid in rows:
        if uid_failed_for(user_id, uid):
            mark_lock_sent(user_id, city_id, uid)
            log.info("登录账号 %s 自动锁敌跳过 UID %s，已在失败库",
                     username_of(user_id), uid)
            continue
        why = enqueue_online_attack(user_id, city_id, uid)
        if not why or online_attack_busy(user_id, city_id, uid):
            mark_lock_sent(user_id, city_id, uid)
        if not why:
            n += 1
    return n


def queue_watch_lock(user_id: int, city_id: int, uid: str) -> str:
    """手动给这条订阅排一条自动索敌。人要正在这座城里。成功返回空字符串。

    和扫描自动排的是同一种订单。这个人还没打完时不再排。
    同一座城可以排多个，不同的城最多两座。
    """
    user_id = int(user_id)
    try:
        city_id = int(city_id)
    except (TypeError, ValueError):
        return "城市不对"
    uid = str(uid or "").strip()
    if city_id <= 0 or not uid:
        return "没有这条订阅"
    conn = connect(readonly=True)
    try:
        user = conn.execute(
            "SELECT IFNULL(tier,'初级'), IFNULL(expires_at,'') FROM app_user WHERE id=?",
            (user_id,)).fetchone()
        sub = conn.execute(
            "SELECT last_present FROM watch_sub WHERE user_id=? AND city_id=? AND uid=?",
            (user_id, city_id, uid)).fetchone()
    finally:
        conn.close()
    if not user or not high_tier(user[0]):
        return "自动索敌需要高级订阅"
    if account_expired(user[1]):
        return "账号已过期"
    if not sub:
        return "没有这条订阅"
    if sub[0] is None or int(sub[0]) != 1:
        return "这个人不在这座城"
    if not attack_in_keepalive(user_id):
        return "不在保活，下了订单游戏也登不进去"
    if online_attack_busy(user_id, city_id, uid):
        return "这个人已经有一条还没打完的订单"
    why = enqueue_online_attack(user_id, city_id, uid)
    if why:
        return why
    mark_lock_sent(user_id, city_id, uid)
    log.info("登录账号 %s 手动索敌，城市 %s UID %s", username_of(user_id), city_id, uid)
    return ""


def set_watch_skip(user_id: int, city_id: int, uid: str, on: bool):
    """这一行自动索敌跳过。开着时自动锁敌不排这个人。

    还没开打的自动索敌单会停掉。关掉之后，人还在城里并且这一轮还没排过，就补排一条。
    成功时第一个值是空字符串，第二个值表示这次有没有新排一条。
    """
    user_id = int(user_id)
    try:
        city_id = int(city_id)
    except (TypeError, ValueError):
        return "城市不对", False
    uid = str(uid or "").strip()
    if city_id <= 0 or not uid:
        return "没有这条订阅", False
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        sub = conn.execute(
            "SELECT last_present, IFNULL(lock_sent,0) FROM watch_sub "
            "WHERE user_id=? AND city_id=? AND uid=?",
            (user_id, city_id, uid)).fetchone()
        if not sub:
            conn.commit()
            return "没有这条订阅", False
        conn.execute(
            "UPDATE watch_sub SET lock_skip=? WHERE user_id=? AND city_id=? AND uid=?",
            (1 if on else 0, user_id, city_id, uid))
        if on:
            now = now_ts()
            cur = conn.execute(
                "UPDATE atk_order SET status='ended', reason=?, updated_at=? "
                "WHERE user_id=? AND city_id=? AND uid=? AND IFNULL(auto,0)=1 "
                "AND status='pending'",
                ("已设为跳过", now, user_id, city_id, uid))
            if cur.rowcount:
                conn.execute(
                    "UPDATE watch_sub SET lock_sent=0 "
                    "WHERE user_id=? AND city_id=? AND uid=?",
                    (user_id, city_id, uid))
            conn.commit()
            log.info("登录账号 %s 自动索敌跳过，城市 %s UID %s",
                     username_of(user_id), city_id, uid)
            return "", False
        present = sub[0] is not None and int(sub[0]) == 1
        sent = int(sub[1] or 0)
        conn.commit()
    finally:
        conn.close()
    log.info("登录账号 %s 自动索敌不再跳过，城市 %s UID %s",
             username_of(user_id), city_id, uid)
    if not present or sent:
        return "", False
    if uid_failed_for(user_id, uid):
        mark_lock_sent(user_id, city_id, uid)
        log.info("登录账号 %s 自动索敌不再跳过，但 UID %s 已在失败库，不排",
                 username_of(user_id), uid)
        return "", False
    conn = connect(readonly=True)
    try:
        user = conn.execute(
            "SELECT IFNULL(auto_lock,0), IFNULL(tier,'初级'), IFNULL(expires_at,'') "
            "FROM app_user WHERE id=?",
            (user_id,)).fetchone()
    finally:
        conn.close()
    if (not user or not int(user[0]) or not high_tier(user[1])
            or account_expired(user[2]) or shutdown_due(user_id)
            or not attack_in_keepalive(user_id)):
        return "", False
    why = enqueue_online_attack(user_id, city_id, uid)
    if not why or online_attack_busy(user_id, city_id, uid):
        mark_lock_sent(user_id, city_id, uid)
    return "", not why


def _order_row(r) -> dict:
    kind = str(r[7] or "") if len(r) > 7 else ""
    run_at = str(r[8] or "") if len(r) > 8 else ""
    if str(r[3] or "") != "wait":
        run_at = ""
    name = str(r[9] or "").strip() if len(r) > 9 else ""
    uid = str(r[2] or "")
    if not name and uid:
        conn = connect(readonly=True)
        try:
            name = _known_player_name(conn, uid, r[1])
        finally:
            conn.close()
        if name:
            remember_order_name(r[0], name)
    return {"id": r[0], "city_id": r[1], "uid": uid, "name": name, "status": r[3],
            "reason": r[4], "created_at": beijing_ts(r[5]), "beats": r[6],
            "city_name": "" if kind == "modo" else city_name(r[1]),
            "kind": kind, "run_at": run_at}


_OPEN_ORDER_RANK = {
    "running": 0,
    "blocked": 1,
    "wait": 2,
    "pending": 3,
}


def _order_list_key(r):
    """正在打的排最前，其余按新到旧。"""
    rank = _OPEN_ORDER_RANK.get(str(r[3] or ""), 10)
    return (rank, -int(r[0] or 0))


def list_attack_orders(user_id: int, limit: int = 3) -> list:
    """页面上的订单。还没打完的都列出。打完的最多再补 limit 条。正在打的排最前。

    同一座城的自动索敌可以有很多条，页面不再只留两条没打完的。
    """
    done_limit = max(0, min(int(limit or 3), 3))
    user_id = int(user_id)
    cols = ("id, city_id, IFNULL(uid,''), status, IFNULL(reason,''), created_at, beats, "
            "IFNULL(kind,''), IFNULL(run_at,''), IFNULL(name,'')")
    conn = connect(readonly=True)
    try:
        valid = conn.execute(
            f"SELECT {cols} FROM atk_order WHERE user_id=? "
            "AND status IN ('pending','running','blocked','wait') ORDER BY id DESC LIMIT 40",
            (user_id,)).fetchall()
        done = []
        if done_limit > 0:
            skip = [int(r[0]) for r in valid]
            extra = ""
            args = [user_id]
            if skip:
                extra = " AND id NOT IN (" + ",".join("?" for _ in skip) + ")"
                args.extend(skip)
            args.append(done_limit)
            done = conn.execute(
                f"SELECT {cols} FROM atk_order WHERE user_id=? "
                "AND status NOT IN ('pending','running','blocked','wait')"
                f"{extra} ORDER BY id DESC LIMIT ?",
                args).fetchall()
    finally:
        conn.close()
    rows = list(valid) + list(done)
    rows.sort(key=_order_list_key)
    return [_order_row(r) for r in rows]


def _order_label(kind: str, uid: str, auto) -> str:
    if str(kind or "") == "modo":
        return "摩多"
    if not str(uid or "").strip():
        return "清城"
    if int(auto or 0):
        return "自动锁敌"
    return "打人"


def _attack_log_order(raw, names, cities, conn) -> dict:
    kind = str(raw[8] or "")
    uid = str(raw[3] or "")
    status = str(raw[4] or "")
    city_id = int(raw[2] or 0)
    if kind == "modo":
        city = ""
    elif city_id in cities:
        city = cities[city_id]
    else:
        city = city_name(city_id, conn)
        cities[city_id] = city
    user_id = int(raw[1])
    beats = raw[7]
    run_at = str(raw[9] or "") if status == "wait" else ""
    return {
        "id": int(raw[0]),
        "user_id": user_id,
        "username": names.get(user_id) or "",
        "city_id": city_id,
        "city_name": city,
        "uid": uid,
        "name": str(raw[10] or ""),
        "status": status,
        "reason": str(raw[5] or ""),
        "created_at": beijing_ts(str(raw[6] or "")),
        "beats": None if beats is None else int(beats),
        "kind": kind,
        "label": _order_label(kind, uid, raw[11]),
        "run_at": beijing_ts(run_at) if run_at else "",
    }


def _orders_for_attack_qq(user_ids, names) -> list:
    """还没打完的和最近打完的。同一条清城反复空城再打时，这条会一直留在还没打完里。"""
    slot = ",".join("?" * len(user_ids))
    cols = ("id, user_id, city_id, IFNULL(uid,''), status, IFNULL(reason,''), "
            "created_at, beats, IFNULL(kind,''), IFNULL(run_at,''), IFNULL(name,''), "
            "IFNULL(auto,0)")
    args = tuple(int(item) for item in user_ids)
    conn = connect(readonly=True)
    try:
        open_rows = conn.execute(
            f"SELECT {cols} FROM atk_order WHERE user_id IN ({slot}) "
            "AND status IN ('pending','running','blocked','wait') "
            "ORDER BY id DESC LIMIT 40",
            args).fetchall()
        done_rows = conn.execute(
            f"SELECT {cols} FROM atk_order WHERE user_id IN ({slot}) "
            "AND status NOT IN ('pending','running','blocked','wait') "
            "ORDER BY id DESC LIMIT 40",
            args).fetchall()
        cities = {}
        rows = []
        seen = set()
        for raw in list(open_rows) + list(done_rows):
            if raw[0] in seen:
                continue
            seen.add(raw[0])
            rows.append(_attack_log_order(raw, names, cities, conn))
    finally:
        conn.close()
    rows.sort(key=lambda row: (_OPEN_ORDER_RANK.get(row["status"], 10), -int(row["id"])))
    return rows


def attack_qq_detail(qq: str, days=3):
    """管理员按攻打 QQ 看提交的攻打，以及运行日志里对得上的行。

    没有这个攻打 QQ 返回 None。QQ 不是 5 到 12 位数字则抛 ValueError。
    """
    raw = str(qq or "").strip()
    if not raw.isdigit() or not 5 <= len(raw) <= 12:
        raise ValueError("攻打 QQ 不对")
    try:
        span = int(days)
    except (TypeError, ValueError):
        span = 3
    if span not in (1, 3, 7):
        span = 3
    user_ids = users_bound_to_qq(raw)
    if not user_ids:
        return None
    names = {}
    accounts = []
    for user_id in user_ids:
        name = username_of(user_id)
        names[user_id] = name
        accounts.append({
            "id": user_id,
            "username": name,
            "clear_wait": int(clear_settings(user_id).get("wait_min") or 0),
        })
    orders = _orders_for_attack_qq(user_ids, names)
    from .log import qq_log_lines, qq_task_logs
    lines, lines_cut = qq_log_lines(
        [item["username"] for item in accounts],
        [item["id"] for item in orders],
        raw, span)
    return {
        "qq": raw,
        "days": span,
        "accounts": accounts,
        "orders": orders,
        "lines": lines,
        "lines_cut": bool(lines_cut),
        "tasks": qq_task_logs(raw, span),
    }


def set_page_qr(on: bool, user_id: int = 0) -> None:
    """这个攻打 QQ 的登录二维码显示在它自己的网页上。扫完或进程停了就关掉。"""
    _upsert_signal(_mark_name("pageqr", user_id), "1" if on else "0")
    if not on:
        _upsert_signal(_mark_name("qrpath", user_id), "")


def note_login_qr(path: str, user_id: int = 0) -> None:
    """这次扫码的图写在哪。只给这个攻打 QQ 对应的登录账号看。"""
    _upsert_signal(
        _mark_name("qrpath", user_id), str(path or ""),
        at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"))


def login_qr_path(user_id: int = 0, conn=None) -> str:
    return _signal_value(_mark_name("qrpath", user_id, conn=conn), conn=conn).strip()


def login_qr_at(user_id: int = 0, conn=None) -> str:
    """这张网页二维码是什么时候写下的。页面用它判断该不该换图。"""
    user_id = int(user_id or 0)
    if not user_id:
        return ""
    if page_login_path(user_id, conn=conn):
        return _signal_at(_page_login_key(user_id), conn=conn)
    if login_qr_path(user_id, conn=conn):
        return _signal_at(_mark_name("qrpath", user_id, conn=conn), conn=conn)
    return ""


def _page_login_key(user_id: int) -> str:
    return f"pagelogin-{int(user_id)}"


def set_page_login(user_id: int, path: str) -> None:
    """这个登录账号还没绑定攻打 QQ，网页上单独显示一张二维码。不改攻打进程。"""
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO atk_signal(name, value, at) VALUES (?, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET value=excluded.value, at=excluded.at",
            (_page_login_key(user_id), str(path or ""),
             datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")))
        conn.commit()
    finally:
        conn.close()


def page_login_path(user_id: int, conn=None) -> str:
    if not user_id:
        return ""
    own = conn is None
    if own:
        conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT value FROM atk_signal WHERE name=?",
            (_page_login_key(user_id),)).fetchone()
    finally:
        if own:
            conn.close()
    return str(row[0] or "").strip() if row else ""


def clear_page_login(user_id: int) -> None:
    set_page_login(user_id, "")


def _with_page_qr(status: dict, user_id: int, conn=None) -> dict:
    """网页二维码只属于还没绑定的这个登录账号，不跟攻打进程走。"""
    if not page_login_path(int(user_id), conn=conn):
        return status
    status = dict(status)
    status["qr"] = True
    return status


def unbound_login_waiting() -> bool:
    """有个攻打进程正在等扫码，而且它的登录账号还没有攻打 QQ。自动拉起不要把这张码抢走。"""
    if not proc_online() or proc_phase() != "login":
        return False
    owner = proc_user()
    if not owner:
        return True
    return not attack_qq_of(owner)


def _proc_payload(raw) -> dict:
    try:
        data = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _kept_here(data: dict) -> int:
    here = data.get("here")
    if isinstance(here, bool) or not isinstance(here, int) or here <= 0:
        return 0
    return here


def _kept_int(data: dict, key: str):
    """士气和体力可以是 0。缺了或类型不对就当还没读到。"""
    val = data.get(key)
    if isinstance(val, bool) or not isinstance(val, int):
        return None
    return val


_attack_local = threading.local()
_proc_lock = threading.Lock()
_LANE_RANK = {
    "war": 0, "daily": 1, "blast": 2, "factory": 3, "cards": 4,
    "haoyin": 5, "admiral": 6, "admiral10": 7, "agent10": 7,
    "box_mid": 7, "box_high": 7,
    "pick_general": 8, "pick_staff": 8, "pick_lab": 8, "pick_auto": 8,
    "lab50": 8, "lab10": 8, "plant50": 8,
}


def _assign_legacy_fails(conn) -> None:
    """还没归号的失败记录。只有一条映射时才归给那个攻打 QQ，避免记错人。"""
    rows = conn.execute(
        "SELECT attack_qq FROM app_user WHERE IFNULL(attack_qq,'')!=''"
    ).fetchall()
    if len(rows) != 1 or not str(rows[0][0] or "").strip():
        return
    conn.execute(
        "UPDATE atk_fail SET acct=? WHERE acct='' OR acct='网页' OR "
        "(acct LIKE '网页-%' AND substr(acct, 4) GLOB '[0-9]*')",
        (str(rows[0][0]).strip(),))


def set_lane(name: str) -> None:
    """这条线程算哪一路。状态写库时各写各的，页面只显示优先级最高的一路。"""
    _attack_local.lane = str(name or "")


def current_lane() -> str:
    """这条线程现在记在哪一路。冷却里插打国战时用来做完再改回去。"""
    return str(getattr(_attack_local, "lane", "") or "")


def set_fighting_order(order_id: int) -> None:
    """这条线程正在打的订单。关停后 fighting_order_stopped 变成真。"""
    order_id = int(order_id or 0)
    prev = int(getattr(_attack_local, "order", 0) or 0)
    # 上一单结束就忘掉击败者。挂机时先收到协议、还没领单，名字留着，
    # 下一单因不相邻停下时还能写上是谁。
    if prev and order_id != prev:
        _attack_local.defeater = ""
    _attack_local.order = order_id


def self_defeater() -> str:
    """这一单里，国战被打回首都协议记下的进攻方。没有就是空字符串。"""
    return str(getattr(_attack_local, "defeater", "") or "").strip()


def defeat_clause(name: str = "") -> str:
    """说明里用的那半句。没有名字就是空字符串。"""
    name = str(name or self_defeater() or "").strip()
    if not name:
        return ""
    return f"自己被 {name} 击败"


def _with_defeater(text: str) -> str:
    clause = defeat_clause()
    text = str(text or "").strip()
    if not clause or clause in text:
        return text
    return f"{text}，{clause}" if text else clause


def note_self_defeated(name: str) -> None:
    """收到国战自己被击败的协议。记下进攻方，并写进正在打的订单说明。"""
    name = " ".join(str(name or "").split()).strip()
    if not name:
        return
    _attack_local.defeater = name
    note_desk_hit("down", enemy_name=name, detail=f"自己被 {name} 击败", pressing=True)
    clause = defeat_clause(name)
    order_id = fighting_order_id()
    if not order_id:
        log.info("国战%s", clause)
        return
    try:
        conn = connect()
    except sqlite3.Error:
        return
    try:
        row = conn.execute(
            "SELECT IFNULL(reason,'') FROM atk_order WHERE id=?",
            (order_id,)).fetchone()
        if not row:
            return
        prev = str(row[0] or "").strip()
        if clause in prev:
            return
        text = clause if not prev else f"{prev}，{clause}"
        conn.execute(
            "UPDATE atk_order SET reason=?, updated_at=? WHERE id=?",
            (text, now_ts(), order_id))
        conn.commit()
    except sqlite3.Error:
        return
    finally:
        conn.close()
    log.info("订单 %s %s", order_id, clause)


def fighting_order_stopped() -> bool:
    """网页已经关停当前这一单。没有正在打的订单时不算停。"""
    order_id = int(getattr(_attack_local, "order", 0) or 0)
    if not order_id:
        return False
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT status FROM atk_order WHERE id=?", (order_id,)).fetchone()
    finally:
        conn.close()
    if not row:
        return True
    return str(row[0] or "") != "running"


def set_attack_context(user_id: int, account: str) -> None:
    """这条线程打这个攻打 QQ。同一个 QQ 上的登录账号都会被领到。别的线程有自己的一份。"""
    _attack_local.user = int(user_id or 0)
    _attack_local.qq = str(account or "").strip()
    if _attack_local.qq:
        conn = connect()
        try:
            _assign_legacy_fails(conn)
            conn.commit()
        finally:
            conn.close()


def attack_context_user() -> int:
    return int(getattr(_attack_local, "user", 0) or 0)


def attack_context_qq() -> str:
    return str(getattr(_attack_local, "qq", "") or "").strip()


def attack_context_users() -> list:
    """这条攻打线程要照看的登录账号。同一个攻打 QQ 绑了几个，就都算上。"""
    uin = attack_context_qq()
    if uin:
        ids = users_bound_to_qq(uin)
        if ids:
            return ids
    uid = attack_context_user()
    return [uid] if uid else []


def _identity(user_id: int = 0, conn=None) -> tuple:
    """返回 (登录账号, 攻打 QQ)。查别人时不用这条线程自己的 QQ。"""
    ctx_user = attack_context_user()
    user_id = int(user_id or ctx_user or 0)
    uin = ""
    if not user_id or user_id == ctx_user:
        uin = attack_context_qq()
    if not uin.isdigit() and user_id:
        uin = attack_qq_of(user_id, conn=conn)
    return user_id, str(uin or "").strip()


def _mark_name(kind: str, user_id: int = 0, conn=None) -> str:
    """暂停、挂机、登录、进程状态都以攻打 QQ 为名。还没扫上时才落到登录账号。"""
    uid, uin = _identity(user_id, conn=conn)
    if uin.isdigit():
        return f"{kind}:{uin}"
    if uid:
        return f"{kind}:user:{uid}"
    return kind


def _signal_value(name: str, conn=None) -> str:
    own = conn is None
    if own:
        conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT value FROM atk_signal WHERE name=?", (name,)).fetchone()
    finally:
        if own:
            conn.close()
    return str(row[0] or "") if row else ""


def _signal_at(name: str, conn=None) -> str:
    own = conn is None
    if own:
        conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT at FROM atk_signal WHERE name=?", (name,)).fetchone()
    finally:
        if own:
            conn.close()
    return str(row[0] or "") if row else ""


def _upsert_signal(name: str, value: str, touch: bool = True, at: str = "") -> None:
    conn = connect()
    try:
        stamp = at or now_ts()
        if touch:
            conn.execute(
                "INSERT INTO atk_signal(name, value, at) VALUES (?,?,?) "
                "ON CONFLICT(name) DO UPDATE SET value=excluded.value, at=excluded.at",
                (name, value, stamp))
        else:
            conn.execute(
                "INSERT INTO atk_signal(name, value, at) VALUES (?,?,?) "
                "ON CONFLICT(name) DO UPDATE SET value=excluded.value",
                (name, value, stamp))
        conn.commit()
    finally:
        conn.close()


def _delete_signal(name: str) -> None:
    conn = connect()
    try:
        conn.execute("DELETE FROM atk_signal WHERE name=?", (name,))
        conn.commit()
    finally:
        conn.close()


def _read_named_proc(name: str, conn=None) -> tuple:
    """返回 (内容, 心跳时间, 是否在线, 这一行在不在)。"""
    own = conn is None
    if own:
        conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT value, at FROM atk_signal WHERE name=?", (name,)).fetchone()
    finally:
        if own:
            conn.close()
    if not row:
        return {}, "", False, False
    parsed = _proc_payload(row[0])
    phase = parsed.get("phase") or "offline"
    seen = row[1] or ""
    online = False
    if seen and phase != "offline":
        try:
            dt = datetime.strptime(seen, "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=timezone.utc)
            online = (datetime.now(timezone.utc) - dt).total_seconds() <= 25
        except ValueError:
            online = False
    return parsed, seen, online, True


def _read_user_proc(user_id: int, conn=None) -> tuple:
    """这个登录账号自己的攻打 QQ 的进程。不读别人的。"""
    user_id = int(user_id or 0)
    name = _mark_name("proc", user_id, conn=conn) if user_id else "proc"
    parsed, seen, online, found = _read_named_proc(name, conn=conn)
    if user_id:
        alt_name = f"proc:user:{user_id}"
        if alt_name != name:
            alt, alt_seen, alt_online, alt_found = _read_named_proc(alt_name, conn=conn)
            if alt_found and alt_online and not online:
                return alt, alt_seen, True
    if found:
        return parsed, seen, online
    if name == "proc" or not user_id:
        return {}, "", False
    parsed, seen, online, found = _read_named_proc("proc", conn=conn)
    if not found:
        return {}, "", False
    try:
        owner = int(parsed.get("user") or 0)
    except (TypeError, ValueError):
        owner = 0
    acct = str(parsed.get("acct") or "").strip()
    uin = attack_qq_of(user_id, conn=conn)
    if owner == user_id or (uin and acct == uin):
        return parsed, seen, online
    return {}, "", False


def _read_proc() -> tuple:
    """返回这条线程对应的 (内容, 心跳时间, 是否在线)。"""
    uid = attack_context_user()
    if uid:
        return _read_user_proc(uid)
    parsed, seen, online, _found = _read_named_proc("proc")
    return parsed, seen, online


def proc_online(user_id: int = 0) -> bool:
    uid = int(user_id or attack_context_user() or 0)
    if not uid:
        return False
    return _read_user_proc(uid)[2]


def proc_user() -> int:
    """这条线程的攻打进程属于哪个登录账号。没在跑就是 0。"""
    parsed, _seen, online = _read_proc()
    if not online:
        return 0
    try:
        return int(parsed.get("user") or attack_context_user() or 0)
    except (TypeError, ValueError):
        return 0


def proc_acct() -> str:
    parsed, _seen, online = _read_proc()
    if not online:
        return ""
    return str(parsed.get("acct") or attack_context_qq() or "")


def proc_phase() -> str:
    parsed, _seen, online = _read_proc()
    if not online:
        return "offline"
    return str(parsed.get("phase") or "offline")


def login_for() -> int:
    """这次扫码要绑到哪个登录账号。没有另外指定就是 0。"""
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT value FROM atk_signal WHERE name='login_for'").fetchone()
    finally:
        conn.close()
    if not row:
        return 0
    try:
        return int(row[0] or 0)
    except (TypeError, ValueError):
        return 0


def set_login_for(user_id: int) -> None:
    """这次攻打 QQ 记到哪个登录账号。只由这个人自己的推送登录来写，不按订单去改。"""
    user_id = int(user_id)
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO atk_signal(name, value, at) VALUES ('login_for', ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET value=excluded.value, at=excluded.at",
            (str(user_id), now_ts()))
        conn.commit()
    finally:
        conn.close()


def hand_login_to(user_id: int) -> None:
    """还没绑定攻打 QQ，把这次扫码交给当前点推送的登录账号。正在等扫码时，二维码也转到他的页面上。"""
    user_id = int(user_id)
    set_login_for(user_id)
    set_attack_context(user_id, attack_qq_of(user_id))
    phase = proc_phase()
    if phase in ("", "offline"):
        phase = "login"
    set_attack_status(phase)
    if phase == "login":
        set_page_qr(True)


def clear_login_for() -> None:
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO atk_signal(name, value, at) VALUES ('login_for', '0', ?) "
            "ON CONFLICT(name) DO UPDATE SET value='0', at=excluded.at",
            (now_ts(),))
        conn.commit()
    finally:
        conn.close()


def _foreground(lanes, phase, task, note):
    """几路同时在做时，页面阶段按国战、日常、兵营、战车工厂、开资源卡这个顺序取。"""
    if phase in ("offline", "paused", "login"):
        return phase, "", ""
    best = None
    rank = 99
    for name, item in lanes.items():
        if not isinstance(item, dict) or item.get("phase") not in ("running", "daily"):
            continue
        got = _LANE_RANK.get(name, 9)
        if got < rank:
            rank = got
            best = item
    if best:
        return (best.get("phase") or phase,
                str(best.get("task") or ""), str(best.get("note") or ""))
    if phase != "daily":
        return phase, "", ""
    return phase, task, note


def set_attack_status(phase: str, task: str = "", note: str = "") -> None:
    """这条攻打线程把自己的阶段写进库，键是攻打 QQ。网页只读。所在城市留着。

    分路各记各的。页面上的阶段用还在做的那几路里优先级最高的。
    """
    lane = str(getattr(_attack_local, "lane", "") or "")
    with _proc_lock:
        name = _mark_name("proc")
        prev = _proc_payload(_signal_value(name))
        lanes = prev.get("lanes") if isinstance(prev.get("lanes"), dict) else {}
        lanes = {k: v for k, v in lanes.items() if isinstance(v, dict)}
        if phase == "offline":
            lanes = {}
        elif lane:
            if phase in ("running", "daily"):
                lanes[lane] = {
                    "phase": phase,
                    "task": " ".join(str(task or "").split())[:40],
                    "note": " ".join(str(note or "").split())[:180],
                }
            else:
                lanes.pop(lane, None)
        phase, task, note = _foreground(lanes, phase, task, note)
        data = {"phase": phase}
        if phase == "daily":
            label = " ".join(str(task or "").split())[:40]
            if label:
                data["task"] = label
            text = " ".join(str(note or "").split())[:180]
            if text:
                data["note"] = text
        if lanes:
            data["lanes"] = lanes
        here = _kept_here(prev)
        if here:
            data["here"] = here
        for key in ("morale", "power", "blast", "pop", "metal", "oil", "credit",
                    "camp_thew", "camp_score", "strike_left", "egg_left"):
            val = _kept_int(prev, key)
            if val is not None:
                data[key] = val
        cards = prev.get("cards")
        if isinstance(cards, dict):
            kept = {}
            for key, raw in cards.items():
                if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
                    continue
                kept[str(key)] = int(raw)
            if kept:
                data["cards"] = kept
        user_id = attack_context_user()
        qq = attack_context_qq()
        if user_id:
            data["user"] = user_id
        if qq:
            data["acct"] = qq
        if phase != "offline":
            # 登录中是扫码或重连窗口，不能把上一轮心跳留下，否则页面会当成已经保活。
            if phase != "login":
                link = prev.get("link")
                gap = prev.get("gap")
                if isinstance(link, int) and not isinstance(link, bool) and link > 0:
                    data["link"] = link
                if isinstance(gap, int) and not isinstance(gap, bool) and gap > 0:
                    data["gap"] = gap
            move_note = str(prev.get("move_note") or "").strip()
            if move_note:
                data["move_note"] = move_note
            desk_note = str(prev.get("desk_note") or "").strip()
            if desk_note:
                data["desk_note"] = desk_note
        _upsert_signal(name, json.dumps(data, ensure_ascii=False))


def attack_here_id() -> int:
    """这个攻打 QQ 上次记下的所在城市。没读到是 0。"""
    parsed, _seen, _online = _read_proc()
    return _kept_here(parsed)


def stored_attack_here(user_id: int, conn=None) -> tuple:
    """保活线程已经记下的所在城市。不向游戏再要一次。离线或还没读到返回 (0, "")。"""
    parsed, _seen, online = _read_user_proc(int(user_id or 0), conn=conn)
    if not online:
        return 0, ""
    here_id = _kept_here(parsed)
    if not here_id:
        return 0, ""
    name = city_name(here_id, conn=conn)
    text = f"{here_id} {name}".strip() if name else str(here_id)
    return here_id, text


def note_attack_here(city_id, power=None, morale=None) -> None:
    """记下这个攻打 QQ 当前所在城市，以及面板上的体力和士气。

    页面上的体力就是国战行动力。没读到的那一项留着上次的数。
    库写失败不影响正在打的那一单。进程已停则不改。
    """
    try:
        cid = int(city_id or 0)
    except (TypeError, ValueError):
        cid = 0
    got_city = not isinstance(city_id, bool) and cid > 0
    got_power = isinstance(power, int) and not isinstance(power, bool)
    got_morale = isinstance(morale, int) and not isinstance(morale, bool)
    if not got_city and not got_power and not got_morale:
        return
    if not attack_context_user() and not attack_context_qq():
        return
    with _proc_lock:
        name = _mark_name("proc")
        try:
            data = _proc_payload(_signal_value(name))
            if not data or data.get("phase") == "offline":
                return
            if got_city:
                data["here"] = cid
            if got_power:
                data["power"] = int(power)
            if got_morale:
                data["morale"] = int(morale)
            _upsert_signal(name, json.dumps(data, ensure_ascii=False))
        except sqlite3.Error:
            return


def note_attack_blast(count) -> bool:
    """记下这个攻打号当前的爆破兵数量。没变就不写库。写失败返回 False。"""
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        return False
    if not attack_context_user() and not attack_context_qq():
        return False
    with _proc_lock:
        name = _mark_name("proc")
        try:
            data = _proc_payload(_signal_value(name))
            if not data or data.get("phase") == "offline":
                return False
            if data.get("blast") == count:
                return True
            data["blast"] = count
            _upsert_signal(name, json.dumps(data, ensure_ascii=False))
            return True
        except sqlite3.Error:
            return False


def note_attack_pop(count) -> bool:
    """记下基地人口。没变就不写库。"""
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        return False
    if not attack_context_user() and not attack_context_qq():
        return False
    with _proc_lock:
        name = _mark_name("proc")
        try:
            data = _proc_payload(_signal_value(name))
            if not data or data.get("phase") == "offline":
                return False
            if data.get("pop") == count:
                return True
            data["pop"] = count
            _upsert_signal(name, json.dumps(data, ensure_ascii=False))
            return True
        except sqlite3.Error:
            return False


def attack_pop(user_id: int):
    """网页上的基地人口。还没算出来是 None，可以是 0。"""
    parsed, _seen, _online = _read_user_proc(int(user_id))
    return _kept_int(parsed, "pop")


def attack_blast_count(user_id: int):
    """网页上的当前爆破兵数量。还没读到兵册是 None，可以是 0。"""
    parsed, _seen, _online = _read_user_proc(int(user_id))
    return _kept_int(parsed, "blast")


def note_attack_wallet(metal=None, oil=None, credit=None) -> bool:
    """记下基地里的金属、石油和勋章。没变就不写库。写失败返回 False。"""
    vals = {}
    for key, raw in (("metal", metal), ("oil", oil), ("credit", credit)):
        if raw is None:
            continue
        if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
            continue
        vals[key] = int(raw)
    if not vals:
        return False
    if not attack_context_user() and not attack_context_qq():
        return False
    with _proc_lock:
        name = _mark_name("proc")
        try:
            data = _proc_payload(_signal_value(name))
            if not data or data.get("phase") == "offline":
                return False
            if all(data.get(key) == val for key, val in vals.items()):
                return True
            data.update(vals)
            _upsert_signal(name, json.dumps(data, ensure_ascii=False))
            return True
        except sqlite3.Error:
            return False


def note_guild_camp(thew=None, score=None) -> bool:
    """记下这一场公会战役的体力和当前积分。没读到的那一项不写。"""
    vals = {}
    if isinstance(thew, int) and not isinstance(thew, bool) and thew >= 0:
        vals["camp_thew"] = thew
    if isinstance(score, int) and not isinstance(score, bool) and score >= 0:
        vals["camp_score"] = score
    if not vals:
        return False
    if not attack_context_user() and not attack_context_qq():
        return False
    with _proc_lock:
        name = _mark_name("proc")
        try:
            data = _proc_payload(_signal_value(name))
            if not data or data.get("phase") == "offline":
                return False
            if all(data.get(key) == val for key, val in vals.items()):
                return True
            data.update(vals)
            _upsert_signal(name, json.dumps(data, ensure_ascii=False))
            return True
        except sqlite3.Error:
            return False


def guild_camp_live(user_id: int) -> dict:
    """页面上的公会战役体力和当前积分。还没读到是 None，可以是 0。"""
    parsed, _seen, _online = _read_user_proc(int(user_id))
    return {
        "thew": _kept_int(parsed, "camp_thew"),
        "score": _kept_int(parsed, "camp_score"),
    }


def note_attack_cards(counts) -> bool:
    """记下攻打号背包里这几种卡的张数。没变就不写库。"""
    if not isinstance(counts, dict) or not counts:
        return False
    vals = {}
    for key, raw in counts.items():
        if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
            continue
        vals[str(key)] = int(raw)
    if not vals:
        return False
    if not attack_context_user() and not attack_context_qq():
        return False
    with _proc_lock:
        name = _mark_name("proc")
        try:
            data = _proc_payload(_signal_value(name))
            if not data or data.get("phase") == "offline":
                return False
            prev = data.get("cards") if isinstance(data.get("cards"), dict) else {}
            if all(prev.get(key) == val for key, val in vals.items()):
                return True
            merged = {str(k): int(v) for k, v in prev.items()
                      if isinstance(v, int) and not isinstance(v, bool) and v >= 0}
            merged.update(vals)
            data["cards"] = merged
            _upsert_signal(name, json.dumps(data, ensure_ascii=False))
            return True
        except sqlite3.Error:
            return False


def attack_cards(user_id: int) -> dict:
    """网页上的卡数量。还没读到背包的那一项是 None，可以是 0。"""
    parsed, _seen, _online = _read_user_proc(int(user_id))
    raw = parsed.get("cards") if isinstance(parsed.get("cards"), dict) else {}
    return {key: _kept_int(raw, key)
            for key in ("general", "staff", "lab", "auto", "drink", "agent", "recruit", "explore",
                        "box_mid", "box_high", "box_mid_key", "box_high_key")}


def attack_wallet(user_id: int) -> dict:
    """网页上的基地金属、石油和勋章。还没读到的那一项是 None，可以是 0。"""
    parsed, _seen, _online = _read_user_proc(int(user_id))
    return {
        "metal": _kept_int(parsed, "metal"),
        "oil": _kept_int(parsed, "oil"),
        "credit": _kept_int(parsed, "credit"),
    }


def note_attack_move_text(text: str, user_id: int = 0) -> None:
    """页面上的「目前在」旁边显示这次移动的结果。进程已停则不改。"""
    user_id = int(user_id or attack_context_user() or 0)
    if not user_id and not attack_context_qq():
        return
    name = _mark_name("proc", user_id) if user_id else _mark_name("proc")
    with _proc_lock:
        try:
            data = _proc_payload(_signal_value(name))
            if not data or data.get("phase") == "offline":
                return
            data["move_note"] = " ".join(str(text or "").split())[:160]
            _upsert_signal(name, json.dumps(data, ensure_ascii=False))
        except sqlite3.Error:
            return


def note_desk_text(text: str, user_id: int = 0) -> None:
    """指挥测试写在进程状态上，给管理页看。进程已停则不改。"""
    user_id = int(user_id or attack_context_user() or 0)
    if not user_id and not attack_context_qq():
        return
    name = _mark_name("proc", user_id) if user_id else _mark_name("proc")
    with _proc_lock:
        try:
            data = _proc_payload(_signal_value(name))
            if not data or data.get("phase") == "offline":
                return
            data["desk_note"] = " ".join(str(text or "").split())[:200]
            _upsert_signal(name, json.dumps(data, ensure_ascii=False))
        except sqlite3.Error:
            return


def request_attack_move(user_id: int, city_id) -> str:
    """让这条攻打线程移动到指定城。只走路，不打那座城。成功返回空字符串。"""
    user_id = int(user_id)
    try:
        cid = int(str(city_id).strip())
    except (TypeError, ValueError, AttributeError):
        return "城市不对"
    if cid <= 0:
        return "要选移动到哪座城"
    label = city_name(cid)
    if not label:
        return "这座城不在目录里"
    if shutdown_due(user_id):
        return "已定时关闭，不再执行任务"
    if not attack_qq_of(user_id):
        return "还没绑定攻打 QQ"
    status = attack_status(user_id)
    if not status.get("online"):
        return "攻打没在跑，不能移动"
    if status.get("paused"):
        return "攻打暂停着，先点继续再移动"
    where = f"{cid} {label}"
    if status.get("phase") == "running":
        note = f"打完这一单就移动到 {where}"
    else:
        note = f"开始移动到 {where}"
    _upsert_signal(_mark_name("move", user_id), str(cid))
    note_attack_move_text(note, user_id)
    poke_attack(user_id)
    return ""


def attack_move_pending(user_id: int = 0) -> int:
    """这条攻打线程还没开始的移动目标。没有返回 0。"""
    user_id = int(user_id or attack_context_user() or 0)
    if not user_id or (shutdown_due(user_id) and shutdown_covers_context()):
        return 0
    raw = _signal_value(_mark_name("move", user_id)).strip()
    try:
        cid = int(raw or 0)
    except ValueError:
        return 0
    return cid if cid > 0 else 0


def take_attack_move() -> int:
    """领走这次移动。领过就不再走第二次。"""
    user_id = attack_context_user()
    cid = attack_move_pending(user_id)
    if not cid:
        return 0
    _delete_signal(_mark_name("move", user_id))
    return cid


def restore_attack_move(city_id: int) -> None:
    """移动走到一半被超级强攻打断。把目标放回去，重新登录后再走。"""
    user_id = int(attack_context_user() or 0)
    try:
        cid = int(city_id or 0)
    except (TypeError, ValueError):
        return
    if not user_id or cid <= 0:
        return
    _upsert_signal(_mark_name("move", user_id), str(cid))
    mark_attack_resume(user_id)


_DESK_OPS = ("move", "morale", "open", "attack", "clear")


def _parse_desk(raw) -> tuple:
    text = str(raw or "").strip()
    parts = text.split(":")
    op = parts[0] if parts else ""
    if op not in _DESK_OPS:
        return "", 0, 0, ""
    try:
        cid = int(parts[1] or 0) if len(parts) > 1 else 0
    except ValueError:
        return "", 0, 0, ""
    page = 0
    uid = ""
    if op == "attack" and len(parts) > 2:
        uid = str(parts[2] or "").strip()
        if uid and not uid.isdigit():
            return "", 0, 0, ""
    elif len(parts) > 2:
        try:
            page = int(parts[2] or 0)
        except ValueError:
            return "", 0, 0, ""
    if op != "morale" and cid <= 0:
        return "", 0, 0, ""
    if op != "open" or page < 0:
        page = 0
    if op != "attack":
        uid = ""
    return op, cid, page, uid


def note_game_country(country, user_id: int = 0) -> None:
    """攻打线程读到国家后记在登录账号上。没变就不写。"""
    try:
        country = int(country or 0)
    except (TypeError, ValueError):
        return
    if isinstance(country, bool) or country <= 0:
        return
    ids = [int(user_id)] if int(user_id or 0) else []
    if not ids:
        ids = [int(x) for x in attack_context_users() if int(x or 0) > 0]
    if not ids:
        return
    remembered = getattr(_attack_local, "game_country", None)
    key = (tuple(ids), country)
    if remembered == key:
        return
    conn = connect()
    try:
        conn.executemany(
            "UPDATE app_user SET game_country=? WHERE id=? AND IFNULL(game_country,0)!=?",
            [(country, uid, country) for uid in ids])
        conn.commit()
    except sqlite3.Error:
        return
    finally:
        conn.close()
    _attack_local.game_country = key


def squad_seat(user_id: int = 0) -> str:
    """已加入，而且编队任务在进行或暂停时，返回 run 或 pause。否则空。"""
    user_id = int(user_id or attack_context_user() or 0)
    if user_id <= 0:
        return ""
    try:
        conn = connect(readonly=True)
    except sqlite3.Error:
        return ""
    try:
        row = conn.execute(
            "SELECT IFNULL(t.task,'idle') FROM war_member m "
            "JOIN war_team t ON t.id=m.team_id "
            "WHERE m.user_id=? AND IFNULL(m.status,'wait')='in' "
            "AND IFNULL(t.task,'idle') IN ('run','pause') "
            "ORDER BY t.id DESC LIMIT 1",
            (user_id,)).fetchone()
    except sqlite3.Error:
        return ""
    finally:
        conn.close()
    return str(row[0]) if row else ""


def squad_holds(user_id: int = 0) -> bool:
    """这个号正在编队任务里。自己的攻打和日常先不领。"""
    return bool(squad_seat(user_id))


def note_desk_driving(on: bool) -> None:
    """这条线程正在做编队指令。这段时间个人任务的停手不要打断它。"""
    _attack_local.desk_cmd = bool(on)
    if not on:
        _attack_local.desk_from_run = False


def desk_driving() -> bool:
    return bool(getattr(_attack_local, "desk_cmd", False))


def desk_from_run() -> bool:
    """这一条编队指令是任务进行中接下来的。"""
    return bool(getattr(_attack_local, "desk_from_run", False))


def fight_hold() -> str:
    """该停手时的原因。编队指令自己在做时，暂停或结束后也要停。"""
    if attack_paused():
        return "已暂停"
    seat = squad_seat()
    if desk_driving():
        if seat == "pause":
            return "编队已暂停"
        if desk_from_run() and seat != "run":
            return "编队任务结束"
        if member_held() and not desk_hold_pass():
            return "队员已暂停"
        return ""
    if seat in ("run", "pause"):
        return "编队任务中"
    return ""


def _desk_src_name(user_id: int) -> str:
    return _mark_name("desk_src", user_id)


def _desk_run_name(user_id: int) -> str:
    return _mark_name("desk_run", user_id)


def _desk_preempt_name(user_id: int) -> str:
    return _mark_name("desk_preempt", user_id)


def _desk_from_run_name(user_id: int) -> str:
    return _mark_name("desk_from_run", user_id)


def _desk_open_name(user_id: int) -> str:
    return _mark_name("desk_open", user_id)


def _side_open(user_id: int) -> tuple:
    """指挥者占着主信号时，队员自己的打开。没有返回 ("", 0, 0, "")。"""
    user_id = int(user_id or 0)
    if not user_id:
        return "", 0, 0, ""
    op, cid, page, uid = _parse_desk(_signal_value(_desk_open_name(user_id)))
    if op != "open" or cid <= 0:
        return "", 0, 0, ""
    return op, cid, page, uid


def _fight_busy_name(user_id: int) -> str:
    return _mark_name("fightbusy", user_id)


def note_fight_busy(on: bool) -> None:
    """这条攻打线程正在进攻。地图攻打不写 phase=running，打开提示靠这个判断。"""
    depth = int(getattr(_attack_local, "fight_busy", 0) or 0)
    if on:
        depth += 1
    else:
        depth = max(0, depth - 1)
    _attack_local.fight_busy = depth
    user_id = int(attack_context_user() or 0)
    name = _fight_busy_name(user_id)
    if depth:
        _upsert_signal(name, "1")
    else:
        _delete_signal(name)


def fight_busy(user_id: int = 0) -> bool:
    """这个登录账号的攻打 QQ 正在进攻。没有则假。"""
    user_id = int(user_id or attack_context_user() or 0)
    if not user_id:
        return False
    return _signal_value(_fight_busy_name(user_id)).strip() == "1"


def _desk_job_name(user_id: int) -> str:
    return _mark_name("desk_job", user_id)


def _desk_job_again_name(user_id: int) -> str:
    return _mark_name("desk_job_again", user_id)


def _desk_job_from_name(user_id: int) -> str:
    return _mark_name("desk_job_from", user_id)


def _desk_saved_name(user_id: int) -> str:
    return _mark_name("desk_saved", user_id)


def _desk_saved_src_name(user_id: int) -> str:
    return _mark_name("desk_saved_src", user_id)


def _desk_saved_again_name(user_id: int) -> str:
    return _mark_name("desk_saved_again", user_id)


def _desk_saved_from_name(user_id: int) -> str:
    return _mark_name("desk_saved_from", user_id)


def _desk_saved_open_name(user_id: int) -> str:
    return _mark_name("desk_saved_open", user_id)


def member_held(user_id: int = 0) -> bool:
    """指挥者暂停了这个已加入队员正在进行的任务。"""
    user_id = int(user_id or attack_context_user() or 0)
    if user_id <= 0:
        return False
    try:
        conn = connect(readonly=True)
    except sqlite3.Error:
        return False
    try:
        row = conn.execute(
            "SELECT 1 FROM war_member m "
            "JOIN war_team t ON t.id=m.team_id "
            "WHERE m.user_id=? AND IFNULL(m.status,'wait')='in' "
            "AND IFNULL(m.held,0)=1 "
            "AND IFNULL(t.task,'idle') IN ('run','pause') "
            "ORDER BY t.id DESC LIMIT 1",
            (user_id,)).fetchone()
    except sqlite3.Error:
        return False
    finally:
        conn.close()
    return bool(row)


def desk_hold_pass() -> bool:
    """暂停期间指挥者新下的指令，这一条可以继续做。"""
    return bool(getattr(_attack_local, "desk_hold_pass", False))


def _desk_mark(op, city_id, page=0, uid="") -> str:
    op = str(op or "")
    try:
        cid = int(city_id or 0)
        page = int(page or 0)
    except (TypeError, ValueError):
        return ""
    uid = str(uid or "").strip()
    if op == "open" and page > 0:
        return f"{op}:{cid}:{page}"
    if uid:
        return f"{op}:{cid}:{uid}"
    return f"{op}:{cid}"


def _note_desk_job(user_id, op, city_id, page, uid, src, again, from_run) -> None:
    mark = _desk_mark(op, city_id, page, uid)
    if not user_id or not mark:
        return
    _upsert_signal(_desk_job_name(user_id), mark)
    _upsert_signal(_desk_run_name(user_id), src if src in ("lead", "self") else "lead")
    if again:
        _upsert_signal(_desk_job_again_name(user_id), again)
    else:
        _delete_signal(_desk_job_again_name(user_id))
    if from_run:
        _upsert_signal(_desk_job_from_name(user_id), "run")
    else:
        _delete_signal(_desk_job_from_name(user_id))


def _clear_desk_job(user_id: int) -> None:
    if not user_id:
        return
    _delete_signal(_desk_job_name(user_id))
    _delete_signal(_desk_job_again_name(user_id))
    _delete_signal(_desk_job_from_name(user_id))


def _clear_desk_saved(user_id: int) -> None:
    if not user_id:
        return
    _delete_signal(_desk_saved_name(user_id))
    _delete_signal(_desk_saved_src_name(user_id))
    _delete_signal(_desk_saved_again_name(user_id))
    _delete_signal(_desk_saved_from_name(user_id))
    _delete_signal(_desk_saved_open_name(user_id))


def park_member_desk(user_id: int) -> None:
    """记下这个号正在做或还没领走的指挥，暂停后启动时接着做。"""
    user_id = int(user_id or 0)
    if user_id <= 0:
        return
    job = _signal_value(_desk_job_name(user_id)).strip()
    side = _signal_value(_desk_open_name(user_id)).strip()
    if job:
        mark = job
        src = desk_running_source(user_id) or "lead"
        again = _signal_value(_desk_job_again_name(user_id)).strip()
        from_run = _signal_value(_desk_job_from_name(user_id)).strip() == "run"
    else:
        mark = _signal_value(_mark_name("desk", user_id)).strip()
        src = desk_order_source(user_id) or "lead"
        again = _signal_value(_mark_name("deskagain", user_id)).strip()
        from_run = _signal_value(_desk_from_run_name(user_id)).strip() == "run"
        if mark or side:
            clear_desk(user_id)
    if not mark and not side:
        _clear_desk_saved(user_id)
        return
    if side:
        _upsert_signal(_desk_saved_open_name(user_id), side)
    else:
        _delete_signal(_desk_saved_open_name(user_id))
    if not mark:
        return
    _upsert_signal(_desk_saved_name(user_id), mark)
    _upsert_signal(_desk_saved_src_name(user_id), src if src in ("lead", "self") else "lead")
    if again:
        _upsert_signal(_desk_saved_again_name(user_id), again)
    else:
        _delete_signal(_desk_saved_again_name(user_id))
    if from_run:
        _upsert_signal(_desk_saved_from_name(user_id), "run")
    else:
        _delete_signal(_desk_saved_from_name(user_id))


def unpark_member_desk(user_id: int) -> None:
    """启动后把暂停时记下的指挥排回去。"""
    user_id = int(user_id or 0)
    if user_id <= 0:
        return
    mark = _signal_value(_desk_saved_name(user_id)).strip()
    side = _signal_value(_desk_saved_open_name(user_id)).strip()
    op, cid, page, uid = _parse_desk(mark)
    src = _signal_value(_desk_saved_src_name(user_id)).strip()
    again = _signal_value(_desk_saved_again_name(user_id)).strip()
    from_run = _signal_value(_desk_saved_from_name(user_id)).strip() == "run"
    _clear_desk_saved(user_id)
    if side:
        _upsert_signal(_desk_open_name(user_id), side)
        poke_attack(user_id)
    if not op:
        return
    _upsert_signal(_mark_name("desk", user_id), mark)
    _upsert_signal(_desk_src_name(user_id), src if src in ("lead", "self") else "lead")
    if from_run or squad_seat(user_id) == "run":
        _upsert_signal(_desk_from_run_name(user_id), "run")
    else:
        _delete_signal(_desk_from_run_name(user_id))
    if again and again == uid:
        _upsert_signal(_mark_name("deskagain", user_id), again)
    else:
        _delete_signal(_mark_name("deskagain", user_id))
    poke_attack(user_id)


def clear_member_pause(user_id: int) -> None:
    """这个号离开编队或任务结束时，清掉指挥者按下的暂停。"""
    user_id = int(user_id or 0)
    if user_id <= 0:
        return
    conn = connect()
    try:
        conn.execute("UPDATE war_member SET held=0 WHERE user_id=?", (user_id,))
        conn.commit()
    except sqlite3.Error:
        return
    finally:
        conn.close()
    _clear_desk_saved(user_id)
    _clear_desk_job(user_id)


def desk_order_source(user_id: int = 0) -> str:
    """还没领走的指挥是谁排的。lead 是指挥者，self 是队员自己。没有则空。"""
    user_id = int(user_id or 0)
    if not user_id:
        return ""
    src = _signal_value(_desk_src_name(user_id))
    return src if src in ("lead", "self") else ""


def desk_running_source(user_id: int = 0) -> str:
    """正在做的指挥是谁排的。没有则空。"""
    user_id = int(user_id or attack_context_user() or 0)
    if not user_id:
        return ""
    src = _signal_value(_desk_run_name(user_id))
    return src if src in ("lead", "self") else ""


def note_desk_preempt(user_id: int) -> None:
    """指挥者抢占了队员自己的操作。提示只留一条，页面取走就清掉。"""
    user_id = int(user_id or 0)
    if user_id <= 0:
        return
    _upsert_signal(_desk_preempt_name(user_id), "指挥者已接管，你刚才的操作先停下。")


def take_desk_preempt(user_id: int) -> str:
    """取出并清掉这一次抢占提示。没有则空。"""
    user_id = int(user_id or 0)
    if user_id <= 0:
        return ""
    name = _desk_preempt_name(user_id)
    text = " ".join(_signal_value(name).split())
    if text:
        _delete_signal(name)
    return text


def clear_desk_run(user_id: int = 0) -> None:
    user_id = int(user_id or attack_context_user() or 0)
    if user_id:
        _delete_signal(_desk_run_name(user_id))
        _clear_desk_job(user_id)
    _attack_local.desk_hold_pass = False


def request_desk(user_id: int, op: str, city_id=0, page=0, uid="", source="lead", again=False) -> str:
    """给这条攻打线程排一条指挥。成功返回空字符串。打开城市时可指定页，从 0 起。攻打时可指定 UID。

    source 为 self 时是队员自己操作，低于指挥者。指挥者再排一条会换掉队员自己的，并留下一次提示。
    指挥者正在调动时，队员仍可打开城市和翻页；打开不换掉指挥者那一条。
    again 为真时，这一次单人进攻跳过战败库拦截。
    """
    user_id = int(user_id or 0)
    op = str(op or "")
    source = "self" if str(source or "") == "self" else "lead"
    if op not in _DESK_OPS:
        return "没有这个操作"
    try:
        cid = int(city_id or 0)
    except (TypeError, ValueError):
        return "城市不对"
    try:
        page = int(page or 0)
    except (TypeError, ValueError):
        return "页码不对"
    if page < 0 or page > 2000:
        return "页码不对"
    if op != "open":
        page = 0
    uid = str(uid or "").strip()
    if uid and (op != "attack" or not uid.isdigit()):
        return "UID 不对"
    if op != "attack":
        uid = ""
    label = ""
    if op != "morale":
        if cid <= 0:
            return "要选一座城"
        label = city_name(cid)
        if not label:
            return "这座城不在目录里"
    if shutdown_due(user_id):
        return "已定时关闭，不再执行任务"
    if not attack_qq_of(user_id):
        return "还没绑定攻打 QQ"
    status = attack_status(user_id)
    if not status.get("online"):
        return "攻打没在跑，不能操作"
    if status.get("paused"):
        return "攻打暂停着，先点继续"
    pending_src = desk_order_source(user_id)
    running_src = desk_running_source(user_id)
    lead_busy = pending_src == "lead" or running_src == "lead"
    if source == "self" and lead_busy and op != "open":
        return "指挥者正在调动，先等这一条"
    if source == "lead" and (pending_src == "self" or running_src == "self"):
        note_desk_preempt(user_id)
    verb = {"move": "移动到", "attack": "攻打", "open": "打开", "morale": "补士气", "clear": "清城"}[op]
    where = verb if op == "morale" else f"{verb} {cid} {label}".strip()
    if op == "open" and page > 0:
        where = f"{where} 第 {page + 1} 页"
    if uid:
        where = f"{where} 的 {uid}"
    fighting = fight_busy(user_id) or status.get("phase") == "running"
    if op == "open" and fighting:
        note = f"等冷却后{where}"
    elif fighting:
        note = f"打完这一单就{where}"
    else:
        note = f"开始{where}"
    if op == "open" and page > 0:
        mark = f"{op}:{cid}:{page}"
    elif uid:
        mark = f"{op}:{cid}:{uid}"
    else:
        mark = f"{op}:{cid}"
    pending_op = desk_pending(user_id)[0]
    if source == "self" and op == "open" and pending_src == "lead" and pending_op:
        _upsert_signal(_desk_open_name(user_id), mark)
        note_desk_text(note, user_id)
        poke_attack(user_id)
        return ""
    if source == "self" and op == "open":
        _delete_signal(_desk_open_name(user_id))
    _upsert_signal(_mark_name("desk", user_id), mark)
    _upsert_signal(_desk_src_name(user_id), source)
    if squad_seat(user_id) == "run":
        _upsert_signal(_desk_from_run_name(user_id), "run")
    else:
        _delete_signal(_desk_from_run_name(user_id))
    if again and op == "attack" and uid:
        _upsert_signal(_mark_name("deskagain", user_id), uid)
    else:
        _delete_signal(_mark_name("deskagain", user_id))
    note_desk_text(note, user_id)
    poke_attack(user_id)
    return ""


def clear_desk(user_id: int) -> None:
    """丢掉还没领走的指挥。关掉接受指挥时用。"""
    user_id = int(user_id or 0)
    if user_id:
        _delete_signal(_mark_name("desk", user_id))
        _delete_signal(_desk_src_name(user_id))
        _delete_signal(_mark_name("deskagain", user_id))
        _delete_signal(_desk_from_run_name(user_id))
        _delete_signal(_desk_open_name(user_id))
        _clear_desk_saved(user_id)


def desk_pending(user_id: int = 0) -> tuple:
    """这条攻打线程还没领走的指挥。没有返回 ("", 0, 0, "")。"""
    user_id = int(user_id or attack_context_user() or 0)
    if not user_id or (shutdown_due(user_id) and shutdown_covers_context()):
        return "", 0, 0, ""
    return _parse_desk(_signal_value(_mark_name("desk", user_id)))


def desk_waiting(user_id: int = 0) -> bool:
    op, _city, _page, _uid = desk_pending(user_id)
    if op:
        return True
    user_id = int(user_id or attack_context_user() or 0)
    if not user_id or (shutdown_due(user_id) and shutdown_covers_context()):
        return False
    return _side_open(user_id)[0] == "open"


def desk_open_ready(user_id: int = 0) -> bool:
    """还没领走的打开，含指挥者调动期间队员自己的那一条。"""
    user_id = int(user_id or attack_context_user() or 0)
    op, cid, _page, _uid = desk_pending(user_id)
    if op == "open" and cid > 0:
        return True
    if not user_id or (shutdown_due(user_id) and shutdown_covers_context()):
        return False
    op, cid, _page, _uid = _side_open(user_id)
    return op == "open" and cid > 0


def take_open_desk() -> tuple:
    """冷却里只领打开。没有打开返回 (0, 0)。不改正在做的那条指挥。"""
    user_id = attack_context_user()
    op, cid, page, _uid = desk_pending(user_id)
    from_side = False
    if op != "open" or cid <= 0:
        if not user_id or (shutdown_due(user_id) and shutdown_covers_context()):
            return 0, 0
        op, cid, page, _uid = _side_open(user_id)
        from_side = True
        if op != "open" or cid <= 0:
            return 0, 0
    had_run = bool(desk_running_source(user_id))
    src = "self" if from_side else (desk_order_source(user_id) or "lead")
    if from_side:
        _delete_signal(_desk_open_name(user_id))
    else:
        _delete_signal(_mark_name("desk", user_id))
        _delete_signal(_desk_src_name(user_id))
        _delete_signal(_mark_name("deskagain", user_id))
        _delete_signal(_desk_from_run_name(user_id))
    if not had_run:
        _upsert_signal(_desk_run_name(user_id), src)
        _attack_local.open_claimed_run = True
    return cid, page


def release_open_desk() -> None:
    """冷却里插入的打开做完。若领走时没有别的指挥在做，清掉这次占用。"""
    if getattr(_attack_local, "open_claimed_run", False):
        _attack_local.open_claimed_run = False
        clear_desk_run()


def take_desk() -> tuple:
    """领走这次指挥。领过就不再做第二次。"""
    user_id = attack_context_user()
    op, cid, page, uid = desk_pending(user_id)
    from_side = False
    if not op:
        if user_id and not (shutdown_due(user_id) and shutdown_covers_context()):
            op, cid, page, uid = _side_open(user_id)
            from_side = bool(op)
        if not op:
            return "", 0, 0, ""
    src = "self" if from_side else (desk_order_source(user_id) or "lead")
    again = _signal_value(_mark_name("deskagain", user_id)).strip()
    from_run = _signal_value(_desk_from_run_name(user_id)).strip() == "run"
    if not from_run:
        from_run = squad_seat(user_id) == "run"
    if from_side:
        _delete_signal(_desk_open_name(user_id))
    else:
        _delete_signal(_mark_name("desk", user_id))
        _delete_signal(_desk_src_name(user_id))
        _delete_signal(_mark_name("deskagain", user_id))
        _delete_signal(_desk_from_run_name(user_id))
    _upsert_signal(_desk_run_name(user_id), src)
    _attack_local.desk_again = again if again and again == uid else ""
    _attack_local.desk_from_run = from_run
    _attack_local.desk_hold_pass = member_held(user_id)
    _note_desk_job(user_id, op, cid, page, uid, src, _attack_local.desk_again, from_run)
    return op, cid, page, uid


def desk_again_uid() -> str:
    """这一次领走的指挥是否要跳过战败库。没有则空。"""
    return str(getattr(_attack_local, "desk_again", "") or "").strip()


def restore_desk(op: str, city_id: int, page: int = 0, uid: str = "") -> None:
    """指挥做到一半被超级强攻打断。放回去，重新登录后再做。"""
    user_id = int(attack_context_user() or 0)
    op = str(op or "")
    try:
        cid = int(city_id or 0)
        page = int(page or 0)
    except (TypeError, ValueError):
        return
    uid = str(uid or "").strip()
    if not user_id or op not in _DESK_OPS:
        return
    if op != "morale" and cid <= 0:
        return
    if op != "open" or page < 0:
        page = 0
    if op != "attack" or not uid.isdigit():
        uid = ""
    if op == "open" and page > 0:
        mark = f"{op}:{cid}:{page}"
    elif uid:
        mark = f"{op}:{cid}:{uid}"
    else:
        mark = f"{op}:{cid}"
    pending_op = desk_pending(user_id)[0]
    if op == "open" and pending_op and pending_op != "open":
        _upsert_signal(_desk_open_name(user_id), mark)
        mark_attack_resume(user_id)
        return
    _upsert_signal(_mark_name("desk", user_id), mark)
    if desk_from_run() or squad_seat(user_id) == "run":
        _upsert_signal(_desk_from_run_name(user_id), "run")
    again = desk_again_uid()
    if again and again == uid:
        _upsert_signal(_mark_name("deskagain", user_id), again)
    mark_attack_resume(user_id)


def save_desk_look(payload: dict, user_id: int = 0) -> None:
    """打开城市后的玩家列表，给管理页看。"""
    user_id = int(user_id or attack_context_user() or 0)
    if not user_id:
        return
    try:
        raw = json.dumps(payload, ensure_ascii=False)
    except (TypeError, ValueError):
        return
    try:
        _upsert_signal(_mark_name("desklook", user_id), raw[:24000])
    except sqlite3.Error:
        return


def load_desk_look(user_id: int) -> dict:
    user_id = int(user_id or 0)
    if not user_id:
        return {}
    try:
        data = json.loads(_signal_value(_mark_name("desklook", user_id)) or "{}")
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def request_attack_here(user_id: int) -> str:
    """让这条攻打线程读一次当前城市、士气和体力。成功返回空字符串。"""
    user_id = int(user_id or 0)
    if shutdown_due(user_id):
        return "已定时关闭，不再执行任务"
    if not attack_qq_of(user_id):
        return "还没绑定攻打 QQ"
    status = attack_status(user_id)
    if not status.get("online"):
        return "攻打没在跑"
    if status.get("phase") == "login" or status.get("need_login"):
        return "还在登录，连上后再看所在城市"
    _upsert_signal(_mark_name("hereask", user_id), "1")
    poke_attack(user_id)
    return ""


def attack_here_pending(user_id: int = 0) -> bool:
    """页面刚打开国战助手，还没读这一次所在城市。"""
    user_id = int(user_id or attack_context_user() or 0)
    if not user_id or (shutdown_due(user_id) and shutdown_covers_context()):
        return False
    return _signal_value(_mark_name("hereask", user_id)).strip() == "1"


def take_attack_here() -> bool:
    """领走这一次查看。领过就不再读第二次。"""
    user_id = attack_context_user()
    if not attack_here_pending(user_id):
        return False
    _delete_signal(_mark_name("hereask", user_id))
    return True


def note_strike(left) -> bool:
    """记下精准打击剩余次数。可以是 0。"""
    if isinstance(left, bool) or not isinstance(left, int) or left < 0:
        return False
    if not attack_context_user() and not attack_context_qq():
        return False
    with _proc_lock:
        name = _mark_name("proc")
        try:
            data = _proc_payload(_signal_value(name))
            if not data or data.get("phase") == "offline":
                return False
            if data.get("strike_left") == left:
                return True
            data["strike_left"] = left
            _upsert_signal(name, json.dumps(data, ensure_ascii=False))
            return True
        except sqlite3.Error:
            return False


def strike_live(user_id: int):
    """页面上的精准打击剩余次数。还没读到是 None。"""
    parsed, _seen, _online = _read_user_proc(int(user_id))
    return _kept_int(parsed, "strike_left")


def note_egg(left) -> bool:
    """记下还能砸的彩蛋。可以是 0。"""
    if isinstance(left, bool) or not isinstance(left, int) or left < 0:
        return False
    if not attack_context_user() and not attack_context_qq():
        return False
    with _proc_lock:
        name = _mark_name("proc")
        try:
            data = _proc_payload(_signal_value(name))
            if not data or data.get("phase") == "offline":
                return False
            if data.get("egg_left") == left:
                return True
            data["egg_left"] = left
            _upsert_signal(name, json.dumps(data, ensure_ascii=False))
            return True
        except sqlite3.Error:
            return False


def egg_live(user_id: int):
    """页面上还能砸的彩蛋。还没读到是 None。"""
    parsed, _seen, _online = _read_user_proc(int(user_id))
    return _kept_int(parsed, "egg_left")


def note_wargame(board=None, result=None, battle=None, update_battle=False) -> None:
    """记下军事演习场地和最近一次进攻结果。没绑攻打号就不写。"""
    if not attack_context_user() and not attack_context_qq():
        return
    name = _mark_name("wargame")
    try:
        prev = json.loads(_signal_value(name) or "{}")
    except ValueError:
        prev = {}
    if not isinstance(prev, dict):
        prev = {}
    if isinstance(board, dict):
        lands = {}
        sites = []
        for row in board.get("sites") or []:
            if not isinstance(row, dict):
                continue
            uid = str(row.get("uid") or "")
            vacant = not uid
            try:
                land = int(row.get("country") or 0)
            except (TypeError, ValueError):
                land = 0
            if land not in lands:
                lands[land] = country_name(land) or (str(land) if land else "")
            try:
                power = int(row.get("power") or 0)
            except (TypeError, ValueError):
                power = 0
            try:
                sid = int(row.get("id") or 0)
                lv = int(row.get("lv") or 0)
            except (TypeError, ValueError):
                continue
            if sid <= 0:
                continue
            sites.append({
                "id": sid,
                "lv": lv,
                "uid": uid[:64],
                "name": str(row.get("name") or ("" if vacant else uid))[:32],
                "power": 0 if vacant or power <= 0 else power,
                "country": lands[land],
                "truce": bool(row.get("truce")) and not vacant,
                "mine": bool(row.get("mine")) and not vacant,
                "home": bool(row.get("home")) and not vacant,
                "empty": vacant,
            })
        if sites or not isinstance(prev.get("sites"), list):
            prev["sites"] = sites
        token = board.get("token")
        prev["token"] = token if isinstance(token, int) and not isinstance(token, bool) else None
        prev["partial"] = bool(board.get("partial"))
        prev["empty"] = int(board.get("empty") or 0) if not isinstance(board.get("empty"), bool) else 0
        occ = board.get("occupy") if isinstance(board.get("occupy"), dict) else None
        if occ:
            try:
                prev["occupy"] = {
                    "id": int(occ.get("id") or 0),
                    "lv": int(occ.get("lv") or 0),
                    "end": int(occ.get("end") or 0),
                }
            except (TypeError, ValueError):
                prev["occupy"] = None
        else:
            prev["occupy"] = None
        who = board.get("self")
        if isinstance(who, str) and who.strip():
            prev["self"] = who.strip()[:64]
    if result is not None:
        prev["result"] = " ".join(str(result or "").split())[:1200]
    if update_battle:
        prev["battle"] = _clean_wargame_battle(battle)
    _upsert_signal(name, json.dumps(prev, ensure_ascii=False))


def wargame_live(user_id: int) -> dict:
    """页面上的演习场名单和最近一次结果。还没拉过就是空名单。"""
    raw = _signal_value(_mark_name("wargame", int(user_id)))
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    sites = []
    for row in data.get("sites") or []:
        if isinstance(row, dict) and row.get("id") and (row.get("uid") or row.get("empty")):
            sites.append(row)
    token = data.get("token")
    occ = data.get("occupy") if isinstance(data.get("occupy"), dict) else None
    empty = data.get("empty")
    return {
        "token": token if isinstance(token, int) and not isinstance(token, bool) else None,
        "partial": bool(data.get("partial")),
        "occupy": occ,
        "sites": sites,
        "empty": empty if isinstance(empty, int) and not isinstance(empty, bool) else 0,
        "result": str(data.get("result") or ""),
        "battle": _clean_wargame_battle(data.get("battle")),
        "briefs": _wargame_briefs(data.get("self")),
    }


def _arena_lane(lane: str) -> str:
    return "worldarena" if str(lane or "") == "world" else "arena"


def _arena_rows(raw) -> list:
    rows = []
    for row in raw or []:
        if not isinstance(row, dict):
            continue
        uid = str(row.get("uid") or "").strip()
        try:
            rank = int(row.get("rank"))
        except (TypeError, ValueError):
            continue
        if not uid or rank < 0 or rank > 1_000_000:
            continue
        rows.append({
            "rank": rank,
            "uid": uid[:64],
            "name": str(row.get("name") or "")[:32],
            "npc": bool(row.get("npc")),
        })
    return rows


def _arena_fights(raw) -> list:
    out = []
    for row in raw or []:
        if not isinstance(row, dict):
            continue
        battle = _clean_wargame_battle(row.get("battle"))
        uid = str(row.get("uid") or "").strip()
        if not uid or not battle:
            continue
        try:
            rank = int(row.get("rank"))
        except (TypeError, ValueError):
            rank = -1
        out.append({
            "uid": uid[:64],
            "name": str(row.get("name") or "")[:32],
            "rank": rank if rank >= 0 else -1,
            "at": str(row.get("at") or "")[:32],
            "won": bool(row.get("won")),
            "battle": battle,
        })
        if len(out) >= 10:
            break
    return out


def note_arena(lane, board=None, result=None, battle=None, update_battle=False, fight=None) -> None:
    """记下国家争霸或超级争霸的名单和最近对战。没绑攻打号就不写。"""
    if not attack_context_user() and not attack_context_qq():
        return
    name = _mark_name(_arena_lane(lane))
    try:
        prev = json.loads(_signal_value(name) or "{}")
    except ValueError:
        prev = {}
    if not isinstance(prev, dict):
        prev = {}
    if isinstance(board, dict):
        prev["rows"] = _arena_rows(board.get("rows"))
        token = board.get("token")
        prev["token"] = token if isinstance(token, int) and not isinstance(token, bool) else None
        rank = board.get("rank")
        prev["rank"] = rank if isinstance(rank, int) and not isinstance(rank, bool) and rank >= 0 else None
        score = board.get("score")
        prev["score"] = score if isinstance(score, int) and not isinstance(score, bool) else None
    if result is not None:
        prev["result"] = " ".join(str(result or "").split())[:1200]
    if update_battle:
        prev["battle"] = _clean_wargame_battle(battle)
    if isinstance(fight, dict) and fight.get("battle"):
        item_battle = _clean_wargame_battle(fight.get("battle"))
        uid = str(fight.get("uid") or "").strip()
        if uid and item_battle:
            try:
                rank = int(fight.get("rank"))
            except (TypeError, ValueError):
                rank = -1
            item = {
                "uid": uid[:64],
                "name": str(fight.get("name") or "")[:32],
                "rank": rank if rank >= 0 else -1,
                "at": beijing_ts(now_ts()),
                "won": bool(fight.get("won")),
                "battle": item_battle,
            }
            kept = [row for row in _arena_fights(prev.get("fights")) if row["uid"] != item["uid"] or row["at"] != item["at"]]
            prev["fights"] = [item] + kept[:9]
            prev["battle"] = item_battle
    _upsert_signal(name, json.dumps(prev, ensure_ascii=False))


def arena_live(user_id: int, lane: str) -> dict:
    """页面上的争霸名单和留下的对战。还没拉过就是空名单。"""
    raw = _signal_value(_mark_name(_arena_lane(lane), int(user_id)))
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    token = data.get("token")
    rank = data.get("rank")
    score = data.get("score")
    return {
        "token": token if isinstance(token, int) and not isinstance(token, bool) else None,
        "rank": rank if isinstance(rank, int) and not isinstance(rank, bool) and rank >= 0 else None,
        "score": score if isinstance(score, int) and not isinstance(score, bool) else None,
        "rows": _arena_rows(data.get("rows")),
        "result": str(data.get("result") or ""),
        "battle": _clean_wargame_battle(data.get("battle")),
        "fights": _arena_fights(data.get("fights")),
    }


def _battle_deep(battle) -> bool:
    for lane in (battle or {}).get("lanes") or []:
        if isinstance(lane, dict) and (lane.get("general") or lane.get("adviser")):
            return True
    return False


def _same_phase(left, right) -> bool:
    return bool(left and right and left.get("phase1") == right.get("phase1")
                and left.get("climax") == right.get("climax"))


def _plain_wargame(raw):
    """已经是简易战报就返回空，否则返回去掉将领和参谋之后的 JSON。"""
    try:
        data = json.loads(raw or "")
    except ValueError:
        return ""
    simple = _simple_wargame(data)
    if not simple:
        return ""
    text = json.dumps(simple, ensure_ascii=False)
    return "" if text == raw else text


def _shrink_older_wargame(conn, me, keep_id):
    """只留这一场的将领和参谋，更早的改回简易战报。"""
    rows = conn.execute(
        "SELECT id, battle FROM wargame_recent WHERE self_uid=? AND id!=?",
        (me, int(keep_id))).fetchall()
    for rid, raw in rows:
        plain = _plain_wargame(raw)
        if plain:
            conn.execute("UPDATE wargame_recent SET battle=? WHERE id=?", (plain, rid))
    kept = conn.execute(
        "SELECT enemy_uid, battle FROM wargame_recent WHERE id=?",
        (int(keep_id),)).fetchone()
    kept_uid = str(kept[0] or "") if kept else ""
    kept_battle = str(kept[1] or "") if kept else ""
    for uid, raw in conn.execute(
            "SELECT enemy_uid, battle FROM wargame_brief WHERE self_uid=?", (me,)):
        if str(uid or "") == kept_uid:
            if kept_battle and raw != kept_battle:
                conn.execute(
                    "UPDATE wargame_brief SET battle=? WHERE self_uid=? AND enemy_uid=?",
                    (kept_battle, me, uid))
            continue
        plain = _plain_wargame(raw)
        if plain:
            conn.execute(
                "UPDATE wargame_brief SET battle=? WHERE self_uid=? AND enemy_uid=?",
                (plain, me, uid))


def _keep_latest_detail(pairs, battle):
    """库里的旧记录没有将领时，用还留在页面上的最近一场详细战报补上。"""
    full = _clean_wargame_battle(battle)
    if not _battle_deep(full) or not pairs:
        return
    fights = pairs[0].get("fights") or []
    if not fights or _battle_deep(fights[0].get("battle")):
        return
    if _same_phase(fights[0].get("battle"), full):
        fights[0]["battle"] = full


def _simple_wargame(battle):
    """简易战报只留阶段、决战和分路的时间、品阶、间隔。将领和参谋不留。"""
    cleaned = _clean_wargame_battle(battle)
    if not cleaned:
        return None
    lanes = []
    kept = False
    for lane in cleaned.get("lanes") or []:
        row = {}
        if isinstance(lane, dict):
            for key in ("seconds", "self", "enemy", "selfGrade", "enemyGrade"):
                if key in lane:
                    row[key] = lane[key]
                    kept = True
        lanes.append(row)
    if kept:
        cleaned["lanes"] = lanes
    else:
        cleaned.pop("lanes", None)
    return cleaned


def save_wargame_brief(self_uid, enemy_uid, enemy_name, battle) -> None:
    """按自己和对方的游戏编号留下战报。最近一场保留将领和参谋，更早的只留简易战报。"""
    me = str(self_uid or "").strip()[:64]
    them = str(enemy_uid or "").strip()[:64]
    if not me or not them:
        return
    brief = _clean_wargame_battle(battle)
    if not brief:
        return
    name = str(enemy_name or "").strip()[:32]
    payload = json.dumps(brief, ensure_ascii=False)
    stamp = now_ts()
    try:
        conn = connect()
        try:
            old = conn.execute(
                "SELECT battle, at FROM wargame_brief WHERE self_uid=? AND enemy_uid=?",
                (me, them)).fetchone()
            have = conn.execute(
                "SELECT COUNT(*) FROM wargame_recent WHERE self_uid=? AND enemy_uid=?",
                (me, them)).fetchone()[0]
            if not have and old and old[0] != payload:
                conn.execute(
                    "INSERT INTO wargame_recent(self_uid, enemy_uid, enemy_name, battle, at) "
                    "VALUES (?,?,?,?,?)",
                    (me, them, name, old[0], old[1] or stamp))
            cur = conn.execute(
                "INSERT INTO wargame_recent(self_uid, enemy_uid, enemy_name, battle, at) "
                "VALUES (?,?,?,?,?)",
                (me, them, name, payload, stamp))
            _shrink_older_wargame(conn, me, cur.lastrowid)
            stale = conn.execute(
                "SELECT id FROM wargame_recent WHERE self_uid=? AND enemy_uid=? "
                "ORDER BY id DESC LIMIT -1 OFFSET 10",
                (me, them)).fetchall()
            if stale:
                conn.execute(
                    "DELETE FROM wargame_recent WHERE id IN (%s)"
                    % ",".join("?" * len(stale)),
                    [row[0] for row in stale])
            conn.execute(
                "INSERT INTO wargame_brief(self_uid, enemy_uid, enemy_name, battle, at) "
                "VALUES (?,?,?,?,?) "
                "ON CONFLICT(self_uid, enemy_uid) DO UPDATE SET "
                "enemy_name=CASE WHEN excluded.enemy_name!='' "
                "THEN excluded.enemy_name ELSE wargame_brief.enemy_name END, "
                "battle=excluded.battle, at=excluded.at",
                (me, them, name, payload, stamp))
            conn.commit()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        log.info("简易战报没写上：%s", exc)
        return
    if not attack_context_user() and not attack_context_qq():
        return
    mark = _mark_name("wargame")
    try:
        prev = json.loads(_signal_value(mark) or "{}")
    except ValueError:
        prev = {}
    if not isinstance(prev, dict) or prev.get("self") == me:
        return
    prev["self"] = me
    try:
        _upsert_signal(mark, json.dumps(prev, ensure_ascii=False))
    except sqlite3.Error as exc:
        log.info("简易战报没写上自己的编号：%s", exc)


def _wargame_briefs(self_uid) -> list:
    me = str(self_uid or "").strip()[:64]
    if not me:
        return []
    conn = connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT enemy_uid, enemy_name, battle FROM wargame_brief "
            "WHERE self_uid=? ORDER BY at DESC",
            (me,)).fetchall()
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    out = []
    for uid, name, raw in rows:
        try:
            battle = json.loads(raw or "")
        except ValueError:
            continue
        battle = _clean_wargame_battle(battle)
        if not battle:
            continue
        out.append({"uid": str(uid or ""), "name": str(name or ""), "battle": battle})
    return out


def _brief_clock(stamp) -> str:
    text = str(stamp or "").strip()
    try:
        dt = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return ""
    return dt.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")


def _fight_row(uid, name, raw, at, fight_id):
    try:
        battle = json.loads(raw or "")
    except ValueError:
        return None
    battle = _clean_wargame_battle(battle)
    if not battle:
        return None
    return {
        "uid": str(uid or ""),
        "name": str(name or ""),
        "id": int(fight_id or 0),
        "at": _brief_clock(at),
        "battle": battle,
    }


def _wargame_pairs(self_uid) -> list:
    """同一对最近 10 场。还没进这张表的旧战报补成一场。"""
    me = str(self_uid or "").strip()[:64]
    if not me:
        return []
    conn = connect(readonly=True)
    try:
        recent = conn.execute(
            "SELECT id, enemy_uid, enemy_name, battle, at FROM wargame_recent "
            "WHERE self_uid=? ORDER BY id DESC",
            (me,)).fetchall()
        briefs = conn.execute(
            "SELECT enemy_uid, enemy_name, battle, at FROM wargame_brief WHERE self_uid=?",
            (me,)).fetchall()
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    groups = {}
    order = []

    def put(row):
        if row is None:
            return
        uid = row["uid"]
        if uid not in groups:
            groups[uid] = {"uid": uid, "name": row["name"], "fights": []}
            order.append(uid)
        elif row["name"] and not groups[uid]["name"]:
            groups[uid]["name"] = row["name"]
        if len(groups[uid]["fights"]) < 10:
            groups[uid]["fights"].append({"id": row["id"], "at": row["at"], "battle": row["battle"]})

    for fight_id, uid, name, raw, at in recent:
        put(_fight_row(uid, name, raw, at, fight_id))
    seen = set(groups)
    for uid, name, raw, at in briefs:
        if str(uid or "") in seen:
            continue
        put(_fight_row(uid, name, raw, at, 0))
    return [groups[uid] for uid in order]


def member_wargame(user_id: int):
    """管理员看这个登录账号打过的简易战报。没有这个账号返回 None。"""
    user_id = int(user_id or 0)
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT username, IFNULL(attack_qq,'') FROM app_user WHERE id=?",
            (user_id,)).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    uin = str(row[1] or "").strip()
    out = {"username": row[0], "attack_qq": uin, "pairs": [], "note": ""}
    if not uin.isdigit():
        out["note"] = "还没绑定攻打 QQ"
        return out
    try:
        data = json.loads(_signal_value(f"wargame:{uin}") or "{}")
    except ValueError:
        data = {}
    self_uid = ""
    if isinstance(data, dict) and isinstance(data.get("self"), str):
        self_uid = data["self"].strip()[:64]
    if not self_uid:
        out["note"] = "还没有军事演习战报"
        return out
    out["pairs"] = _wargame_pairs(self_uid)
    if isinstance(data, dict):
        _keep_latest_detail(out["pairs"], data.get("battle"))
    if not out["pairs"]:
        out["note"] = "还没有军事演习战报"
    return out


def request_camp_live(user_id: int) -> str:
    """读一次公会战役体力和当前积分。高级pro同时读精准打击和彩蛋。成功返回空字符串。"""
    user_id = int(user_id or 0)
    if shutdown_due(user_id):
        return "已定时关闭，不再执行任务"
    if not attack_qq_of(user_id):
        return "还没绑定攻打 QQ"
    status = attack_status(user_id)
    if not status.get("online"):
        return "攻打没在跑"
    if status.get("phase") == "login" or status.get("need_login"):
        return "还在登录，连上后再看体力和积分"
    _upsert_signal(_mark_name("campask", user_id), "1")
    if base_tier(user_tier(user_id)):
        _upsert_signal(_mark_name("strikeask", user_id), "1")
        _upsert_signal(_mark_name("eggask", user_id), "1")
    poke_attack(user_id)
    return ""


def take_camp_live() -> bool:
    """领走这一次查看。领过就不再读第二次。"""
    user_id = attack_context_user()
    if not user_id or (shutdown_due(user_id) and shutdown_covers_context()):
        return False
    if _signal_value(_mark_name("campask", user_id)).strip() != "1":
        return False
    _delete_signal(_mark_name("campask", user_id))
    return True


def take_strike_live() -> bool:
    """领走这一次查看精准打击。领过就不再读第二次。"""
    user_id = attack_context_user()
    if not user_id or (shutdown_due(user_id) and shutdown_covers_context()):
        return False
    if _signal_value(_mark_name("strikeask", user_id)).strip() != "1":
        return False
    _delete_signal(_mark_name("strikeask", user_id))
    return True


def take_egg_live() -> bool:
    """领走这一次查看砸彩蛋。领过就不再读第二次。"""
    user_id = attack_context_user()
    if not user_id or (shutdown_due(user_id) and shutdown_covers_context()):
        return False
    if _signal_value(_mark_name("eggask", user_id)).strip() != "1":
        return False
    _delete_signal(_mark_name("eggask", user_id))
    return True


_EQUIP_CARD_KEYS = ("box_mid", "box_high", "box_mid_key", "box_high_key")
# 点进基地战助手读装备栏。一次请求超过 10 秒还没读到就作废，不再占着信号。
# 失败后再隔 10 秒试下一次，一共最多 3 次。读到箱子和钥匙就停，不为了刷新再读。
EQUIP_ASK_TIMEOUT = 10
EQUIP_ASK_GAP = 10
EQUIP_ASK_TRIES = 3
_equip_lock = threading.Lock()


def _equip_boxes_known(user_id: int) -> bool:
    cards = attack_cards(int(user_id))
    return all(cards.get(key) is not None for key in _EQUIP_CARD_KEYS)


def _equip_load(user_id: int) -> dict:
    raw = _signal_value(_mark_name("equipask", user_id)).strip()
    if not raw:
        return {}
    if raw == "1":
        return {"old": True}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {"old": True}
    if not isinstance(data, dict):
        return {"old": True}
    n, at, st = data.get("n"), data.get("at"), data.get("st")
    if (isinstance(n, bool) or not isinstance(n, int) or n < 1
            or isinstance(at, bool) or not isinstance(at, int) or at < 0
            or st not in ("wait", "send", "miss")):
        return {"old": True}
    return {"n": n, "at": at, "st": st}


def _equip_save(user_id: int, data: dict) -> None:
    _upsert_signal(
        _mark_name("equipask", user_id),
        json.dumps({"n": int(data["n"]), "at": int(data["at"]), "st": data["st"]}))


def _equip_clear(user_id: int) -> None:
    _delete_signal(_mark_name("equipask", user_id))


def _equip_phrase(data: dict) -> str:
    st = data.get("st")
    if st == "send":
        return "正在读装备栏"
    if st == "wait":
        return "正在等攻打线程"
    if st == "miss" and int(data.get("n") or 0) < EQUIP_ASK_TRIES:
        return "正在等攻打线程"
    if st == "miss":
        return "这次没读到装备栏"
    return ""


def _equip_settle(user_id: int) -> dict:
    """超时的这次作废。间隔到了、次数还没用完，就再挂一次。调用方已持有 _equip_lock。"""
    data = _equip_load(user_id)
    if not data:
        return {}
    if shutdown_due(user_id) or data.get("old") or _equip_boxes_known(user_id):
        _equip_clear(user_id)
        return {}
    now = int(time.time())
    if data["st"] in ("wait", "send") and now - int(data["at"]) >= EQUIP_ASK_TIMEOUT:
        log.info("装备栏第 %s 次超过 %s 秒，这次作废", data["n"], EQUIP_ASK_TIMEOUT)
        data = {"n": int(data["n"]), "at": now, "st": "miss"}
        _equip_save(user_id, data)
    if (data["st"] == "miss" and int(data["n"]) < EQUIP_ASK_TRIES
            and now - int(data["at"]) >= EQUIP_ASK_GAP):
        nxt = int(data["n"]) + 1
        log.info("装备栏再读一次，第 %s/%s 次", nxt, EQUIP_ASK_TRIES)
        data = {"n": nxt, "at": now, "st": "wait"}
        _equip_save(user_id, data)
    return data


def request_equip_bag(user_id: int) -> str:
    """进基地战助手时读一次装备栏。已经有箱子和钥匙就不再读。"""
    user_id = int(user_id or 0)
    if shutdown_due(user_id):
        return "已定时关闭，不再执行任务"
    if not attack_qq_of(user_id):
        return "还没绑定攻打 QQ"
    status = attack_status(user_id)
    if not status.get("online"):
        return "攻打没在跑"
    if status.get("phase") == "login" or status.get("need_login"):
        return "还在登录，连上后再看装备栏"
    with _equip_lock:
        if _equip_boxes_known(user_id):
            _equip_clear(user_id)
            return ""
        data = _equip_settle(user_id)
        if shutdown_due(user_id) or _equip_boxes_known(user_id):
            return ""
        st = data.get("st")
        now = int(time.time())
        if st in ("wait", "send"):
            return ""
        if st == "miss" and (
                now - int(data["at"]) < EQUIP_ASK_GAP
                or int(data["n"]) < EQUIP_ASK_TRIES):
            return ""
        _equip_save(user_id, {"n": 1, "at": now, "st": "wait"})
    poke_attack(user_id)
    return ""


def equip_bag_note(user_id: int) -> str:
    """页面上一句。正在等、正在读，或这次没读到。已经有数量就是空。"""
    user_id = int(user_id or 0)
    if not user_id:
        return ""
    with _equip_lock:
        return _equip_phrase(_equip_settle(user_id))


def equip_bag_ready() -> bool:
    """攻打循环里还有一次没超时的读取。没有就返回 False，不要去占收发锁。"""
    user_id = attack_context_user()
    if not user_id:
        return False
    with _equip_lock:
        return _equip_settle(user_id).get("st") == "wait"


def take_equip_bag() -> bool:
    """领走还没超时的这一次，标成正在读。超时就作废，不发包。"""
    user_id = attack_context_user()
    if not user_id:
        return False
    with _equip_lock:
        if shutdown_due(user_id) or _equip_boxes_known(user_id):
            _equip_clear(user_id)
            return False
        data = _equip_load(user_id)
        if not data or data.get("old") or data.get("st") != "wait":
            return False
        now = int(time.time())
        if now - int(data["at"]) >= EQUIP_ASK_TIMEOUT:
            log.info("装备栏第 %s 次超过 %s 秒，这次作废", data["n"], EQUIP_ASK_TIMEOUT)
            _equip_save(user_id, {"n": int(data["n"]), "at": now, "st": "miss"})
            return False
        _equip_save(user_id, {"n": int(data["n"]), "at": int(data["at"]), "st": "send"})
        return True


def finish_equip_bag() -> bool:
    """这一次读完。读到箱子和钥匙就清掉信号并返回 True，否则记下失败。"""
    user_id = attack_context_user()
    if not user_id:
        return False
    with _equip_lock:
        if _equip_boxes_known(user_id):
            _equip_clear(user_id)
            return True
        data = _equip_load(user_id)
        if data.get("st") == "wait":
            return False
        n = int(data["n"]) if data and not data.get("old") else 1
        _equip_save(user_id, {"n": n if n > 0 else 1, "at": int(time.time()), "st": "miss"})
        return False


def note_attack_link(interval: float) -> None:
    """这个攻打 QQ 的游戏心跳刚发出去。挂机时用这个判断连接是不是真的还在。

    扫码或重连还停在登录中时，心跳成功就切到挂机。日常、攻打那些阶段原样留着。
    """
    if not attack_context_user() and not attack_context_qq():
        return
    with _proc_lock:
        name = _mark_name("proc")
        try:
            raw = _signal_value(name)
            data = _proc_payload(raw) if raw else {}
            if data.get("phase") == "offline":
                return
            if not data:
                uid = attack_context_user()
                acct = attack_context_qq() or (attack_qq_of(uid) if uid else "")
                if uid:
                    data["user"] = uid
                if acct:
                    data["acct"] = acct
            data["link"] = int(time.time())
            try:
                gap = int(float(interval))
            except (TypeError, ValueError):
                gap = 0
            if gap > 0:
                data["gap"] = gap
            phase = str(data.get("phase") or "")
            if phase in ("login", "idle", ""):
                data["phase"] = "hold"
            _upsert_signal(name, json.dumps(data, ensure_ascii=False), touch=False)
        except sqlite3.Error:
            return


def _hold_link_ok(data: dict) -> bool:
    """游戏心跳还新鲜，说明这条连接真的保活着。"""
    link = data.get("link")
    if isinstance(link, bool) or not isinstance(link, int) or link <= 0:
        return False
    gap = data.get("gap")
    if isinstance(gap, bool) or not isinstance(gap, int) or gap <= 0:
        gap = 30
    age = time.time() - link
    return age <= max(40, gap * 2 + 10)


def clear_attack_link() -> None:
    """游戏连接已经断开。留下的心跳时间不能再当成还在保活。"""
    if not attack_context_user() and not attack_context_qq():
        return
    with _proc_lock:
        name = _mark_name("proc")
        try:
            raw = _signal_value(name)
            if not raw:
                return
            data = _proc_payload(raw)
            if not data or "link" not in data:
                return
            data.pop("link", None)
            _upsert_signal(name, json.dumps(data, ensure_ascii=False), touch=False)
        except sqlite3.Error:
            return


def attack_link_alive(user_id: int = 0) -> bool:
    """游戏心跳还新鲜。不看阶段，登录中刚连上了也算。"""
    user_id = int(user_id or attack_context_user() or 0)
    if not user_id:
        return False
    parsed, _seen, online = _read_user_proc(user_id)
    if not online:
        return False
    return _hold_link_ok(parsed)


def attack_in_keepalive(user_id: int = 0) -> bool:
    """游戏连接还在，才能继续和接订单。进程心跳还在、游戏没连上，不算。

    登录中只是扫码或重连窗口，即使上一轮心跳还在也不接订单。
    """
    user_id = int(user_id or attack_context_user() or 0)
    if not user_id:
        return False
    parsed, _seen, online = _read_user_proc(user_id)
    if not online:
        return False
    phase = str(parsed.get("phase") or "")
    if phase not in ("hold", "paused", "running", "daily", "queue"):
        return False
    return _hold_link_ok(parsed)


def touch_attack_status() -> None:
    """这条攻打线程还活着就刷新时间。停掉之后不再把「没在跑」刷成在线。"""
    if not attack_context_user() and not attack_context_qq():
        return
    name = _mark_name("proc")
    conn = connect()
    try:
        row = conn.execute(
            "SELECT value FROM atk_signal WHERE name=?", (name,)).fetchone()
        if not row:
            return
        try:
            phase = json.loads(row[0] or "{}").get("phase")
        except json.JSONDecodeError:
            return
        if phase == "offline":
            return
        conn.execute(
            "UPDATE atk_signal SET at=? WHERE name=?", (now_ts(), name))
        conn.commit()
    finally:
        conn.close()


def attack_cookie_logged_in(user_id: int, conn=None) -> bool:
    """这个攻打 QQ 的本地票据里还有没过期的 skey。不访问游戏。"""
    uin = attack_qq_of(int(user_id or 0), conn=conn)
    if not str(uin or "").isdigit():
        return False
    path = user_path(f"accounts/qq-{uin}.json")
    try:
        with open(path, encoding="utf-8") as f:
            jar = json.load(f)
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(jar, list):
        return False
    now = time.time()
    for item in jar:
        if not isinstance(item, dict) or item.get("name") != "skey" or not item.get("value"):
            continue
        exp = item.get("expires")
        if exp in (None, "", 0):
            return True
        try:
            if float(exp) > now:
                return True
        except (TypeError, ValueError):
            return True
    return False


def _fighting_detail(city_id, uid="", name="", kind="") -> str:
    """正在打的这一单，页面上优先写敌人名字。"""
    kind = str(kind or "")
    who = str(name or "").strip() or str(uid or "").strip()
    if kind == "modo":
        return "正在打摩多军团"
    if who:
        return f"正在打 {who}"
    return f"正在清城市 {city_id}"


def _queued_attack_text(row, conn=None) -> str:
    """进程还写着空闲时，队列里已经有单。页面按这张单说，不再说空闲。"""
    if not row:
        return ""
    city_id = int(row[0] or 0)
    uid = str(row[1] or "").strip()
    status = str(row[2] or "")
    kind = str(row[3] or "")
    reason = " ".join(str(row[4] or "").split())
    who = str(row[5] or "").strip() if len(row) > 5 else ""
    who = who or uid
    if kind == "modo":
        where = "摩多军团"
    else:
        city = city_name(city_id, conn=conn)
        where = f"{city_id} {city}".strip() if city else str(city_id)
    if status == "running":
        return _fighting_detail(city_id, uid, who, kind)
    if status == "blocked":
        head = f"有订单在等通路：{where}"
        return f"{head}，{reason}" if reason else head
    if status == "wait":
        return f"有订单等再打：{where}"
    head = f"有订单在排队：{where}"
    if who:
        return f"{head} 的 {who}"
    return head


def attack_status(user_id: int) -> dict:
    """给页面看这个登录账号自己的攻打 QQ。超过 25 秒没心跳就当没在跑。"""
    user_id = int(user_id)
    clear_pause = False
    conn = connect(readonly=True)
    try:
        uin = attack_qq_of(user_id, conn=conn)
        parsed, seen, online = _read_user_proc(user_id, conn=conn)
        phase = parsed.get("phase") or "offline"
        here_id = _kept_here(parsed)
        own = conn.execute(
            "SELECT city_id, IFNULL(uid,''), IFNULL(name,''), IFNULL(kind,'') FROM atk_order "
            "WHERE user_id=? AND status='running' ORDER BY id DESC LIMIT 1",
            (user_id,)).fetchone()
        waiting = conn.execute(
            "SELECT 1 FROM atk_order WHERE user_id=? AND status='blocked' LIMIT 1",
            (user_id,)).fetchone()
        latest = conn.execute(
            "SELECT status, IFNULL(reason,'') FROM atk_order "
            "WHERE user_id=? ORDER BY id DESC LIMIT 1",
            (user_id,)).fetchone()
        queued = conn.execute(
            "SELECT city_id, IFNULL(uid,''), status, IFNULL(kind,''), IFNULL(reason,''), "
            "IFNULL(name,'') "
            "FROM atk_order WHERE user_id=? "
            "AND status IN ('pending','running','blocked','wait') "
            "ORDER BY CASE status WHEN 'running' THEN 0 WHEN 'blocked' THEN 1 "
            "WHEN 'wait' THEN 2 ELSE 3 END, id DESC LIMIT 1",
            (user_id,)).fetchone()
        blocked = attack_qq_blocked(user_id, conn=conn)
        paused = blocked or attack_paused(user_id, conn=conn)
        hold_left = attack_hold_left(user_id, conn=conn)
        always = attack_hold_always(user_id, conn=conn)

        def hold_note(text):
            if always:
                return f"{text}，全天候"
            if hold_left is not None and hold_left > 0:
                return f"{text}，还剩 {(hold_left + 59) // 60} 分钟"
            return text

        page_on = _signal_value(_mark_name("pageqr", user_id, conn=conn), conn=conn) == "1"
        show_qr = bool(
            page_login_path(user_id, conn=conn)
            or (online and phase == "login" and page_on))

        keeping = (
            phase in ("hold", "paused", "running", "daily", "queue")
            and _hold_link_ok(parsed))

        def pack(row: dict) -> dict:
            row = dict(row)
            row["qq"] = uin
            row.setdefault("need_login", False)
            row.setdefault("keepalive", False)
            row = _with_page_qr(row, user_id, conn=conn)
            row["qr_at"] = login_qr_at(user_id, conn=conn) if row.get("qr") else ""
            return row

        mismatch = pack({"online": False, "phase": "offline", "detail": QQ_MISMATCH,
                         "seen_at": beijing_ts(seen), "qr": False, "here": "",
                         "paused": True, "hold_left": None})
        if shutdown_due(user_id, conn=conn):
            return pack({"online": False, "phase": "offline", "detail": "已定时关闭",
                         "seen_at": "", "qr": False, "here": "",
                         "paused": False, "hold_left": None, "shutdown": True,
                         "keepalive": False, "need_login": False})
        if not online:
            # 进程已经停了。暂停只对还在跑的进程有意义。QQ 对不上的暂停留着。
            # 清暂停要写库，等这只只读连接关掉再写，避免登录插不进会话。
            if not blocked and attack_paused(user_id, conn=conn):
                clear_pause = True
            if blocked:
                return mismatch
            if login_expired(user_id, conn=conn):
                return pack({"online": False, "phase": "offline",
                             "detail": login_stop_text(user_id, conn=conn),
                             "seen_at": beijing_ts(seen), "qr": False, "here": "",
                             "paused": False, "hold_left": None})
            return pack({"online": False, "phase": "offline", "detail": "没在跑",
                         "seen_at": beijing_ts(seen), "qr": False, "here": "",
                         "paused": False, "hold_left": None})
        if paused and phase != "login":
            if blocked:
                detail = QQ_MISMATCH
            elif _hold_link_ok(parsed):
                detail = "已暂停"
            else:
                detail = "已暂停，不在保活，先连上再继续"
        elif phase == "login":
            detail = hold_note("登录中")
        elif phase == "daily":
            label = str(parsed.get("task") or "").strip()
            detail = f"正在做{label}" if label else "正在做日常任务"
            note = " ".join(str(parsed.get("note") or "").split())
            if note:
                detail = f"{detail}，{note}"
        elif phase == "hold":
            if _hold_link_ok(parsed):
                detail = hold_note("保活中")
                if waiting:
                    detail = f"{detail}，正在看路径"
            else:
                detail = hold_note("登录中")
        elif phase == "running" and own:
            detail = _fighting_detail(own[0], own[1], own[2], own[3])
        elif phase == "running":
            detail = "正在执行订单"
        else:
            if not _hold_link_ok(parsed):
                detail = hold_note("登录中") if ((hold_left or 0) > 0 or always) else "不在保活，先连上再接订单"
            else:
                detail = _queued_attack_text(queued, conn=conn)
                if not detail:
                    detail = "空闲，等订单"
                    if latest and latest[0] == "failed" and latest[1]:
                        detail = f"空闲。上一单没打成：{latest[1]}"
            if uin and not attack_cookie_logged_in(user_id, conn=conn):
                detail = "登录已失效，请重新扫码"
        here = ""
        if here_id:
            name = city_name(here_id, conn=conn)
            here = f"{here_id} {name}".strip() if name else str(here_id)
        show_hold = (not paused and phase == "hold" and not always
                     and hold_left is not None and hold_left > 0)
        return pack({"online": True, "phase": phase, "detail": detail,
                     "seen_at": beijing_ts(seen), "qr": show_qr, "here": here,
                     "morale": _kept_int(parsed, "morale"),
                     "power": _kept_int(parsed, "power"),
                     "paused": paused, "keepalive": keeping,
                     "hold_left": int(hold_left) if show_hold else None,
                     "move_note": str(parsed.get("move_note") or ""),
                     "desk_note": str(parsed.get("desk_note") or ""),
                     "need_login": bool(
                         uin and phase not in ("login", "running", "hold", "daily")
                         and not paused and not attack_cookie_logged_in(user_id, conn=conn))})
    finally:
        conn.close()
        if clear_pause:
            set_attack_paused(False, user_id)


def _scan_uin_in_cookie() -> str:
    """根目录 cookies.json 里的扫描 QQ。没有文件或还没登录就是空。"""
    path = user_path("cookies.json")
    if not os.path.isfile(path):
        return ""
    try:
        with open(path, encoding="utf-8") as handle:
            jar = json.load(handle)
    except (OSError, ValueError):
        return ""
    picked = ""
    for item in jar if isinstance(jar, list) else []:
        if not isinstance(item, dict) or item.get("name") != "uin":
            continue
        picked = "".join(ch for ch in str(item.get("value") or "").lstrip("o0") if ch.isdigit())
        if "qq.com" in str(item.get("domain") or ""):
            return picked
    return picked


def note_scan_status(uin: str, phase: str) -> None:
    """扫描进程把自己的阶段写进库。网页只读，不写到登录账号上。"""
    uin = "".join(ch for ch in str(uin or "") if ch.isdigit())
    phase = str(phase or "")
    if phase not in ("online", "login", "wait", "offline"):
        phase = "login"
    name = f"scanproc:{uin}" if uin else "scanproc"
    try:
        _upsert_signal(name, json.dumps({"phase": phase, "qq": uin}, ensure_ascii=False))
        if uin:
            _delete_signal("scanproc")
    except sqlite3.Error:
        return


def note_scan_storm(uin: str) -> int:
    """扫描号拒绝了一次超级强攻。按北京时间每天从 0 再计。返回今天的次数。"""
    uin = "".join(ch for ch in str(uin or "") if ch.isdigit())
    day = beijing_day()
    name = f"scanstorm:{uin}" if uin else "scanstorm"
    with _proc_lock:
        data = _proc_payload(_signal_value(name))
        used = int(data.get("used") or 0) if str(data.get("day") or "") == day else 0
        used += 1
        try:
            _upsert_signal(name, json.dumps(
                {"day": day, "used": used, "qq": uin}, ensure_ascii=False))
        except sqlite3.Error:
            return used
    return used


def scan_storm_today(uin: str) -> int:
    """这个扫描号今天已经拒绝的超级强攻。没有记录是 0。"""
    uin = "".join(ch for ch in str(uin or "") if ch.isdigit())
    name = f"scanstorm:{uin}" if uin else "scanstorm"
    data = _proc_payload(_signal_value(name))
    if str(data.get("day") or "") != beijing_day():
        return 0
    try:
        return max(0, int(data.get("used") or 0))
    except (TypeError, ValueError):
        return 0


def _scan_row(qq: str, phase: str, seen: str) -> dict:
    online = False
    if seen and phase != "offline":
        try:
            dt = datetime.strptime(seen, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            online = (datetime.now(timezone.utc) - dt).total_seconds() <= 25
        except ValueError:
            online = False
    if not online:
        phase = "offline"
    detail = {"online": "在线", "wait": "正在等扫码", "login": "登录中"}.get(phase, "掉线")
    return {"qq": qq, "online": online, "phase": phase, "detail": detail,
            "storm_used": scan_storm_today(qq)}


def list_scan_accounts() -> list:
    """每个扫描号现在的状态。超过 25 秒没心跳就当掉线。"""
    conn = connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT name, value, at FROM atk_signal "
            "WHERE name='scanproc' OR name LIKE 'scanproc:%' ORDER BY name"
        ).fetchall()
    finally:
        conn.close()
    found = {}
    for name, value, seen in rows:
        parsed = _proc_payload(value)
        qq = "".join(ch for ch in str(parsed.get("qq") or "") if ch.isdigit())
        if not qq and str(name).startswith("scanproc:"):
            qq = "".join(ch for ch in str(name).split(":", 1)[1] if ch.isdigit())
        row = _scan_row(qq, parsed.get("phase") or "offline", seen or "")
        prev = found.get(qq)
        if prev and prev["online"] and not row["online"]:
            continue
        found[qq] = row
    cookie_uin = _scan_uin_in_cookie()
    if cookie_uin and "" in found and not found[""]["qq"]:
        blank = found.pop("")
        blank["qq"] = cookie_uin
        prev = found.get(cookie_uin)
        if not prev or (blank["online"] and not prev["online"]):
            found[cookie_uin] = blank
    if cookie_uin and cookie_uin not in found:
        found[cookie_uin] = _scan_row(cookie_uin, "offline", "")
    if not found:
        found[""] = _scan_row("", "offline", "")
    named = [row for qq, row in found.items() if qq]
    return named or list(found.values())


def list_attack_fighters() -> list:
    """每个已绑定的攻打 QQ 现在在干什么。主进程用这个看全部线程。"""
    rows = []
    for user_id in mapped_attack_user_ids():
        status = attack_status(user_id)
        rows.append({
            "user_id": user_id,
            "username": username_of(user_id),
            "qq": status.get("qq") or attack_qq_of(user_id),
            "cookie": f"accounts/qq-{status.get('qq') or attack_qq_of(user_id)}.json",
            "online": status.get("online"),
            "phase": status.get("phase"),
            "detail": status.get("detail"),
            "here": status.get("here") or "",
            "paused": status.get("paused"),
            "region": user_region(user_id),
        })
    return rows


def _clock(text) -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""
    parts = raw.split(":")
    if len(parts) not in (2, 3) or any(not p.isdigit() for p in parts[:2]):
        raise ValueError("时间写成 01:00 这样")
    hour, minute = int(parts[0]), int(parts[1])
    if hour > 23 or minute > 59:
        raise ValueError("时间写成 01:00 这样")
    return f"{hour:02d}:{minute:02d}"


def scan_quiet(start: str, end: str, now=None) -> bool:
    """北京时间落在停扫时段里。开始等于结束、或有一边空着，就不停。跨过零点也算。"""
    if not start or not end or start == end:
        return False
    a = int(start[:2]) * 60 + int(start[3:5])
    b = int(end[:2]) * 60 + int(end[3:5])
    now = now or datetime.now(timezone(timedelta(hours=8)))
    cur = now.hour * 60 + now.minute
    if a < b:
        return a <= cur < b
    return cur >= a or cur < b


def parse_page_spans(text):
    """把「0-10; 20-30; 200-230」拆成页段。成功返回 ([(起, 止), ...], "")。

    分号用英文或中文都行。挨着或重叠的段并成一段，并按起始页从小到大排。
    """
    parts = [p.strip() for p in str(text or "").replace("；", ";").split(";") if p.strip()]
    if not parts:
        return [], "写上页码段，例如 0-10; 20-30"
    if len(parts) > 30:
        return [], "一段城市最多 30 段页码"
    spans = []
    for part in parts:
        if not re.fullmatch(r"\d+\s*-\s*\d+", part):
            return [], f"页码段写成 起始-结束，多段用分号隔开。这一段认不出：{part}"
        start_s, end_s = (p.strip() for p in part.split("-", 1))
        start, end = int(start_s), int(end_s)
        if end < start or end > 100000:
            return [], f"页码段 {start}-{end} 无效"
        spans.append((start, end))
    spans.sort()
    merged = []
    for start, end in spans:
        if merged and start <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged, ""


def format_page_spans(spans) -> str:
    return "; ".join(f"{int(start)}-{int(end)}" for start, end in spans)


def collapse_scan_ranges(ranges) -> list:
    """同一座城的多段页码收成一行，给页面的页码段输入框用。"""
    order, bucket = [], {}
    for row in ranges or []:
        if not isinstance(row, dict):
            continue
        try:
            city = int(row.get("city_id") or 0)
            start = int(row.get("start_page") or 0)
            end = int(row.get("end_page"))
        except (TypeError, ValueError):
            continue
        if city <= 0 or start < 0 or end < start:
            continue
        if city not in bucket:
            order.append(city)
            bucket[city] = []
        bucket[city].append((start, end))
    out = []
    for city in order:
        spans, _err = parse_page_spans(format_page_spans(bucket[city]))
        if not spans:
            continue
        out.append({
            "city_id": city,
            "pages": format_page_spans(spans),
            "start_page": spans[0][0],
            "end_page": spans[0][1],
        })
    return out


def get_scan_plan():
    """管理员在页面上保存过的扫描安排。还没保存过返回 None，调用方继续用 config。"""
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT gap_sec, IFNULL(quiet_start,''), IFNULL(quiet_end,''), "
            "IFNULL(ranges_json,'[]') FROM scan_plan WHERE id=1").fetchone()
    finally:
        conn.close()
    if not row:
        return None
    try:
        raw = json.loads(row[3] or "[]")
    except json.JSONDecodeError:
        raw = []
    ranges, jobs = [], []
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            try:
                city = int(item.get("city_id") or 0)
                start_page = int(item.get("start_page") or 0)
                end_page = int(item.get("end_page"))
            except (TypeError, ValueError):
                continue
            if city <= 0 or start_page < 0 or end_page < start_page:
                continue
            ranges.append({"city_id": city, "start_page": start_page, "end_page": end_page})
            jobs.append((city, start_page, end_page))
    start, end = row[1] or "", row[2] or ""
    return {
        "gap_sec": int(row[0] or 300),
        "quiet_start": start,
        "quiet_end": end,
        "quiet": scan_quiet(start, end),
        "ranges": ranges,
        "jobs": jobs,
    }


def save_scan_plan(gap_sec, quiet_start, quiet_end, ranges) -> str:
    """保存扫描安排。返回空字符串表示成功，否则是给页面看的原因。"""
    try:
        gap = int(str(gap_sec).strip())
    except (TypeError, ValueError, AttributeError):
        return "间隔要是数字"
    if gap < 30 or gap > 86400:
        return "间隔要在 30 秒到 24 小时之间"
    try:
        start = _clock(quiet_start)
        end = _clock(quiet_end)
    except ValueError as exc:
        return str(exc)
    if bool(start) != bool(end):
        return "停扫时段要开始和结束都填，或者都留空"
    if start and start == end:
        return "停扫的开始和结束不能是同一分钟"
    if not isinstance(ranges, list):
        return "城市页范围要是列表"
    if len(ranges) > 100:
        return "一座进程最多 100 座城"
    clean, seen = [], set()
    for item in ranges:
        if not isinstance(item, dict):
            return "城市页范围有一条不是对象"
        try:
            city = int(str(item.get("city_id", "")).strip())
        except (TypeError, ValueError, AttributeError):
            return "城市 ID 要是数字"
        if city <= 0:
            return "城市 ID 要大于 0"
        if city in seen:
            return f"城市 {city} 写了两行，多段页码写在同一格，用分号隔开"
        seen.add(city)
        pages = str(item.get("pages") or "").strip()
        if pages:
            spans, why = parse_page_spans(pages)
            if why:
                label = city_name(city) or str(city)
                return f"{label}：{why}"
        else:
            try:
                start_page = int(str(item.get("start_page", "")).strip())
                end_page = int(str(item.get("end_page", "")).strip())
            except (TypeError, ValueError, AttributeError):
                return "城市 ID 和页码要是数字"
            if start_page < 0 or end_page < start_page or end_page > 100000:
                return f"城市 {city} 的页码无效"
            spans = [(start_page, end_page)]
        for start_page, end_page in spans:
            clean.append({
                "city_id": city, "start_page": start_page, "end_page": end_page,
            })
    if len(clean) > 300:
        return "页码段太多"
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO scan_plan(id, gap_sec, quiet_start, quiet_end, ranges_json, updated_at) "
            "VALUES (1,?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET gap_sec=excluded.gap_sec, "
            "quiet_start=excluded.quiet_start, quiet_end=excluded.quiet_end, "
            "ranges_json=excluded.ranges_json, updated_at=excluded.updated_at",
            (gap, start, end, json.dumps(clean, ensure_ascii=False), now_ts()))
        conn.commit()
    finally:
        conn.close()
    return ""


def ask_attack_login(user_id: int = 0) -> None:
    """让这个攻打 QQ 自己的线程去推二维码。不碰别的 QQ。"""
    _upsert_signal(_mark_name("login", user_id), "1")
    poke_attack(user_id)


def mark_login_expired(user_id: int = 0, why: str = "") -> None:
    """登录没挂上。自动拉起不再开线程，等人再点登录。

    why 为 storm 时，是被超级强攻打断后 30 分钟还没登上。
    """
    _upsert_signal(_mark_name("logingive", user_id), "storm" if why == "storm" else "1")


def login_expired(user_id: int = 0, conn=None) -> bool:
    return bool(_signal_value(_mark_name("logingive", user_id, conn=conn), conn=conn))


def login_stop_text(user_id: int = 0, conn=None) -> str:
    """页面上这次停止登录的原因。没停返回空字符串。"""
    val = _signal_value(_mark_name("logingive", user_id, conn=conn), conn=conn)
    if val == "storm":
        return "被超级强攻打断后 30 分钟还没登上，已停止"
    if val:
        return "登录超过 10 分钟，已停止"
    return ""


def clear_login_expired(user_id: int = 0) -> None:
    _delete_signal(_mark_name("logingive", user_id))


def note_attack_logging_in(user_id: int = 0) -> None:
    """点了推送登录或刚拉起线程，游戏还没连上。页面先显示登录中。

    已经挂上游戏的不改，免得把保活中盖成登录中。
    """
    user_id = int(user_id or attack_context_user() or 0)
    if not user_id:
        return
    if attack_in_keepalive(user_id):
        return
    name = _mark_name("proc", user_id)
    with _proc_lock:
        prev = _proc_payload(_signal_value(name))
        phase = str(prev.get("phase") or "")
        if phase in ("running", "daily") and _hold_link_ok(prev):
            return
        data = dict(prev) if prev else {}
        data["phase"] = "login"
        data.pop("link", None)
        data["user"] = user_id
        uin = attack_qq_of(user_id)
        if uin:
            data["acct"] = uin
        _upsert_signal(name, json.dumps(data, ensure_ascii=False))


def take_attack_login() -> bool:
    name = _mark_name("login")
    if _signal_value(name) != "1":
        return False
    _upsert_signal(name, "0")
    return True


def attack_paused(user_id: int = 0, conn=None) -> bool:
    """这个登录账号自己的攻打 QQ 是不是被暂停了。"""
    user_id = int(user_id or attack_context_user() or 0)
    if not user_id:
        return False
    value = _signal_value(_mark_name("pause", user_id, conn=conn), conn=conn)
    if value in ("1", "true"):
        return True
    legacy = _signal_value("pause", conn=conn)
    return bool(user_id) and legacy == str(user_id)


def set_attack_paused(on: bool, user_id: int = 0) -> bool:
    """暂停或继续这个登录账号的攻打 QQ。别的 QQ 的标记不动。"""
    user_id = int(user_id or attack_context_user() or 0)
    if not user_id:
        return False
    name = _mark_name("pause", user_id)
    if on:
        _upsert_signal(name, "1")
        poke_attack(user_id)
        return True
    if _signal_value(name) in ("", "0") and _signal_value("pause") != str(user_id):
        poke_attack(user_id)
        return True
    _upsert_signal(name, "0")
    if _signal_value("pause") == str(user_id):
        _upsert_signal("pause", "0")
    poke_attack(user_id)
    return True


def pause_attack_for(user_id: int, on: bool) -> str:
    """网页上的暂停和继续。只动这个登录账号自己的攻打 QQ。"""
    user_id = int(user_id)
    if not on and attack_qq_blocked(user_id):
        return QQ_MISMATCH
    if not attack_qq_of(user_id):
        return "这个登录账号还没有攻打 QQ"
    if not attack_in_keepalive(user_id):
        if on:
            return "不在保活，先连上再暂停"
        return "不在保活，不能继续接订单"
    if not set_attack_paused(on, user_id):
        return "这个登录账号还没有攻打 QQ"
    return ""


def users_with_open_orders() -> list:
    conn = connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT DISTINCT user_id FROM atk_order "
            "WHERE status IN ('pending','running','blocked','wait')").fetchall()
    finally:
        conn.close()
    return [int(r[0]) for r in rows]


DAILY_KIND_LABEL = {
    "daily": "日常任务",
    "pve": "征战世界",
    "fund": "成就拨款",
    "blast": "爆破兵",
    "factory": "战车工厂",
    "cards": "开资源卡",
    "clean": "清理背包",
    "drop": "摧毁物品",
    "haoyin": "英雄豪饮",
    "admiral": "高级将领单抽",
    "admiral10": "高级将领十连",
    "agent10": "紫色特工令十连",
    "box_mid": "中级补给箱十连",
    "box_high": "高级补给箱十连",
    "pick_general": "换高级将领卡",
    "pick_staff": "换参谋卡",
    "pick_lab": "换实验卡",
    "pick_auto": "换自动化探索卡",
    "lab50": "实验室探索50连",
    "lab10": "实验室探索10连",
    "plant50": "工厂探索50连",
    "auto50": "自动化探索50连",
    "blueprint": "国战图纸奖励",
    "chest": "国家宝箱",
    "guild_camp": "公会战役",
    "camp_reward": "公会战役奖励",
    "camp_print": "公会战役图纸",
    "guild_claim": "公会任务领奖",
    "strike": "精准打击",
    "egg": "欢乐砸彩蛋",
    "wish": "许愿树抽奖",
    "soul_token": "购买军魂领悟令",
    "gift": "开启献礼宝箱",
    "repair_drop": "摧毁建筑修复卡",
    "soul": "将魂兑换",
    "badge": "开启献礼徽章宝箱",
    "donate": "捐献献礼徽章",
    "tribute": "一键献礼",
    "train_book": "英雄训练册",
    "skill_book": "合成参谋技能书",
    "stone": "购买保护石",
    "find_uid": "全图找人",
    "wargame": "军事演习",
    "arena": "国家争霸",
    "world": "超级争霸",
}
_BASE_LANE = (
    "blast", "factory", "cards", "clean", "drop", "haoyin", "admiral", "admiral10", "agent10",
    "box_mid", "box_high",
    "pick_general", "pick_staff", "pick_lab", "pick_auto", "lab50", "lab10", "plant50", "auto50",
)
_BASE_JOB_KINDS = _BASE_LANE
# 活动助手页面上的执行记录，含成就拨款。日常任务的最近执行不带这些。
_ACTIVITY_JOB_KINDS = (
    "fund", "guild_camp", "camp_reward", "camp_print", "strike", "egg", "wargame", "arena", "world",
    "wish", "soul_token", "gift", "repair_drop", "soul", "badge", "donate", "tribute",
    "train_book", "skill_book", "stone", "find_uid",
)
_DAILY_STATUS = {
    "pending": "排队",
    "running": "正在做",
    "done": "做完",
    "failed": "没做成",
    "ended": "已关停",
}
RECOVERING_TEXT = "功能尚在恢复中..."
# 还没和这次抓包对上的入口。页面上不能打开，整轮日常也会跳过。
# 2026-10-24 成就拨款对上了：RceBuildingModify type=70，第 27 号=1。
LOCKED_DAILY_KINDS = frozenset()
LOCKED_DAILY_TASKS = frozenset({
    "修复坦克", "战功排名", "英雄开采",
    "技能书参谋",
    "周任务",
})


# 自动排的公会战役带 friday。这种单不拿来拉起没连上的号。
_FRIDAY_CAMP_JOB = "kind='guild_camp' AND instr(IFNULL(params,''), '\"friday\"')>0"


def users_with_daily_jobs() -> list:
    """还有没做完的日常。周五自动排的公会战役不算，那种单不拉起没连上的号。"""
    conn = connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT DISTINCT user_id FROM daily_job "
            "WHERE status IN ('pending','running') "
            "AND NOT (" + _FRIDAY_CAMP_JOB + ")").fetchall()
    finally:
        conn.close()
    return [int(r[0]) for r in rows]


def users_with_running_orders() -> list:
    """手动订单还标着正在打。服务器停在这一下时，起来要登录接着打。"""
    conn = connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT DISTINCT user_id FROM atk_order "
            "WHERE status='running' AND IFNULL(auto,0)=0").fetchall()
    finally:
        conn.close()
    return [int(r[0]) for r in rows]


def manual_orders_running(user_id: int = 0) -> bool:
    """这个登录账号有没有还在打的手动订单。没指定时看这条线程的攻打 QQ。"""
    user_id = int(user_id or 0)
    ids = executable_users([user_id] if user_id else None)
    if not ids:
        return False
    slot = ",".join("?" * len(ids))
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT 1 FROM atk_order WHERE user_id IN (" + slot + ") AND status='running' "
            "AND IFNULL(auto,0)=0 LIMIT 1",
            tuple(ids)).fetchone()
    finally:
        conn.close()
    return row is not None


def mark_attack_resume(user_id: int = 0) -> None:
    """记下这一单要在进程重新拉起后续打。改回排队之后标记还在，失败了也能再登。"""
    user_id = int(user_id or attack_context_user() or 0)
    if not user_id:
        return
    _upsert_signal(_mark_name("resume", user_id), "1")


def attack_resume_marked(user_id: int = 0) -> bool:
    user_id = int(user_id or attack_context_user() or 0)
    if not user_id:
        return False
    return _signal_value(_mark_name("resume", user_id)) == "1"


def clear_attack_resume(user_id: int = 0) -> None:
    user_id = int(user_id or attack_context_user() or 0)
    if not user_id:
        return
    _delete_signal(_mark_name("resume", user_id))


def users_marked_resume() -> list:
    conn = connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT name FROM atk_signal WHERE value='1' AND name LIKE 'resume:%'"
        ).fetchall()
    finally:
        conn.close()
    ids = []
    for (name,) in rows:
        tail = str(name or "").split(":", 1)[1]
        if tail.startswith("user:"):
            try:
                ids.append(int(tail[5:]))
            except ValueError:
                continue
            continue
        ids.extend(users_bound_to_qq(tail))
    return ids


def users_needing_attack() -> list:
    """主进程要照看的登录账号：还有日常，挂机还没结束，开了全天候，或有一单正在打。

    只是排队、还没开打的订单不拉起。没挂在游戏上就去登录，游戏那边进不去。
    服务器停前正在打的那一单还标着执行中，起来要重新登录接着打。
    定时关闭已经到点的账号不拉起。
    """
    ids = set(users_with_daily_jobs())
    ids.update(users_with_running_orders())
    ids.update(users_marked_resume())
    mapped = mapped_attack_user_ids()
    conn = connect(readonly=True)
    try:
        for user_id in mapped:
            left = attack_hold_left(user_id, conn=conn)
            if left is not None and left > 0:
                ids.add(user_id)
        rows = conn.execute(
            "SELECT id, IFNULL(tier,'初级'), IFNULL(expires_at,'') "
            "FROM app_user WHERE IFNULL(hold_all,0)!=0"
        ).fetchall()
        for user_id, tier, expires in rows:
            if attack_tier(tier) and not account_expired(expires):
                ids.add(int(user_id))
        return sorted(uid for uid in ids if not shutdown_due(uid, conn=conn))
    finally:
        conn.close()


def daily_job_open() -> bool:
    """这个攻打 QQ 上还有没做完的日常。定时关闭到点的账号不算。

    周五自动排的公会战役只在游戏已经连着时算数，掉线后不拿它再登录。
    """
    ids = executable_users()
    if not ids:
        return False
    slot = ",".join("?" * len(ids))
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT 1 FROM daily_job WHERE user_id IN (" + slot + ") "
            "AND status IN ('pending','running') "
            "AND NOT (" + _FRIDAY_CAMP_JOB + ") LIMIT 1",
            tuple(ids)).fetchone()
        if row:
            return True
        rows = conn.execute(
            "SELECT user_id FROM daily_job WHERE user_id IN (" + slot + ") "
            "AND status IN ('pending','running') AND " + _FRIDAY_CAMP_JOB,
            tuple(ids)).fetchall()
    finally:
        conn.close()
    for (user_id,) in rows:
        if attack_in_keepalive(int(user_id)):
            return True
    return False


def _saved_daily_switches(conn, user_id: int):
    """这个账号自己存过的开关。没存过返回 None。"""
    row = conn.execute(
        "SELECT daily_switch FROM app_user WHERE id=?",
        (int(user_id),)).fetchone()
    if not row or not str(row[0] or "").strip():
        return None
    try:
        data = json.loads(row[0])
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    return data


def daily_switches(user_id: int, defaults: dict) -> dict:
    """这个登录账号的每日任务开关。没改过的项用服务器配置。"""
    defaults = defaults if isinstance(defaults, dict) else {}
    base = {}
    for key, val in defaults.items():
        name = str(key or "")
        if not name or name.startswith("_"):
            continue
        base[name] = bool(val)
    conn = connect(readonly=True)
    try:
        saved = _saved_daily_switches(conn, user_id)
    finally:
        conn.close()
    if not saved:
        from . import daily
        for key in daily.HELD_TASKS:
            if key in base:
                base[key] = False
        return base
    for key, val in saved.items():
        name = str(key or "")
        if not name or name.startswith("_"):
            continue
        base[name] = bool(val)
    from . import daily
    for key in daily.HELD_TASKS:
        if key in base:
            base[key] = False
    return base


def set_daily_switch(user_id: int, key: str, on, known, defaults: dict) -> str:
    """记下一项开关。第一次保存时把当前看到的开关整份记下。"""
    key = str(key or "").strip()
    if key in LOCKED_DAILY_TASKS:
        return RECOVERING_TEXT
    allowed = []
    for item in known or []:
        name = str(item or "").strip()
        if name and not name.startswith("_") and name not in allowed:
            allowed.append(name)
    if key not in allowed:
        return "没有这项任务"
    from . import daily
    if key in daily.HELD_TASKS and bool(on):
        return f"{key}暂不执行，反复被拒会打断连接"
    current = daily_switches(user_id, defaults)
    stored = {}
    for name in allowed:
        if name in current:
            stored[name] = bool(current[name])
        else:
            stored[name] = bool((defaults or {}).get(name))
    stored[key] = bool(on)
    conn = connect()
    try:
        saved = _saved_daily_switches(conn, user_id) or {}
        for name, val in saved.items():
            if str(name).startswith("_") and str(name) not in stored:
                stored[str(name)] = val
        cur = conn.execute(
            "UPDATE app_user SET daily_switch=? WHERE id=?",
            (json.dumps(stored, ensure_ascii=False), int(user_id)))
        conn.commit()
        if cur.rowcount != 1:
            return "账号不存在"
        return ""
    finally:
        conn.close()


_CAMPAIGN_END = "_征战终点"


def campaign_stages(user_id: int) -> str:
    """这个登录账号记下的征战终点。空字符串表示没填。"""
    conn = connect(readonly=True)
    try:
        saved = _saved_daily_switches(conn, user_id) or {}
    finally:
        conn.close()
    return str(saved.get(_CAMPAIGN_END) or "").strip()


def daily_schedule(user_id: int) -> str:
    """这个登录账号记下的定时。空字符串表示不定时。"""
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT IFNULL(daily_at,'') FROM app_user WHERE id=?",
            (int(user_id),)).fetchone()
    finally:
        conn.close()
    return str(row[0] or "").strip() if row else ""


def modo_schedule(user_id: int) -> str:
    """这个登录账号记下的刷摩多时刻。空字符串表示不定时。"""
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT IFNULL(modo_at,'') FROM app_user WHERE id=?",
            (int(user_id),)).fetchone()
    finally:
        conn.close()
    return str(row[0] or "").strip() if row else ""


def modo_cards_of(user_id: int) -> int:
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT IFNULL(modo_cards,0) FROM app_user WHERE id=?",
            (int(user_id),)).fetchone()
    finally:
        conn.close()
    return int(row[0] or 0) if row else 0


def set_modo_schedule(user_id: int, raw, cards=None) -> str:
    """记下每天刷摩多的北京时间。空的表示关掉。成功返回空字符串。

    今天这一档已经排过，又改到还没到的时刻，就清掉标记，让新时刻再排一次。
    改到已经过去的时刻则把新时刻记成做过，避免马上再跑一轮。
    带了恢复卡数量就一起记下，到点按这个数量刷。
    """
    if "modo" in LOCKED_DAILY_KINDS:
        return RECOVERING_TEXT
    try:
        at = _clock(raw)
    except ValueError as exc:
        return str(exc)
    card_n = None
    if cards is not None and str(cards).strip() != "":
        try:
            card_n = int(str(cards).strip())
        except (TypeError, ValueError):
            return "恢复卡数量要是数字"
        if card_n < 0 or card_n > 999:
            return "恢复卡数量要是 0 到 999"
    conn = connect()
    try:
        row = conn.execute(
            "SELECT IFNULL(modo_last,'') FROM app_user WHERE id=?",
            (int(user_id),)).fetchone()
        if not row:
            return "账号不存在"
        old_last = str(row[0] or "")
        done_day, sep, done_at = old_last.partition("|")
        ran_today = bool(old_last) and done_day == beijing_day()
        clock = beijing_clock()
        last = old_last
        if at and ran_today and at >= clock and (not sep or done_at != at):
            last = ""
        elif at and ran_today and sep and done_at != at and at < clock:
            last = f"{done_day}|{at}"
        if card_n is None:
            conn.execute(
                "UPDATE app_user SET modo_at=?, modo_last=? WHERE id=?",
                (at, last, int(user_id)))
        else:
            conn.execute(
                "UPDATE app_user SET modo_at=?, modo_last=?, modo_cards=? WHERE id=?",
                (at, last, card_n, int(user_id)))
        conn.commit()
        return ""
    finally:
        conn.close()


def set_daily_schedule(user_id: int, raw) -> str:
    """记下每天跑日常的北京时间。空的表示关掉。成功返回空字符串。

    今天这一档已经排过，又改到还没到的时刻，就清掉标记，让新时刻再排一次。
    改到已经过去的时刻则把新时刻记成做过，避免马上再跑一轮。
    """
    if "daily" in LOCKED_DAILY_KINDS:
        return RECOVERING_TEXT
    try:
        at = _clock(raw)
    except ValueError as exc:
        return str(exc)
    conn = connect()
    try:
        row = conn.execute(
            "SELECT IFNULL(daily_last,'') FROM app_user WHERE id=?",
            (int(user_id),)).fetchone()
        if not row:
            return "账号不存在"
        old_last = str(row[0] or "")
        done_day, sep, done_at = old_last.partition("|")
        ran_today = bool(old_last) and done_day == beijing_day()
        clock = beijing_clock()
        last = old_last
        if at and ran_today and at >= clock and (not sep or done_at != at):
            last = ""
        elif at and ran_today and sep and done_at != at and at < clock:
            last = f"{done_day}|{at}"
        conn.execute(
            "UPDATE app_user SET daily_at=?, daily_last=? WHERE id=?",
            (at, last, int(user_id)))
        conn.commit()
        return ""
    finally:
        conn.close()


def enqueue_due_daily_jobs(guild_defaults=None) -> list:
    """到点且这一档今天还没排过的账号，排一轮日常。

    公会任务不另开线程干等。同一次定时醒来里，开关开着并且距上次已满一小时，
    也在这里再排一次。这一轮做公会任务；授勋或加强授勋今天还没满，并且开关开着，
    就各再拨一次。别的日常仍是每天一档。
    返回刚排上的 user_id。
    """
    if "daily" in LOCKED_DAILY_KINDS:
        return []
    clock = beijing_clock()
    day = beijing_day()
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute(
            "SELECT id, username, daily_at, IFNULL(daily_last,''), IFNULL(expires_at,''), "
            "IFNULL(attack_qq,''), daily_switch "
            "FROM app_user WHERE IFNULL(daily_at,'') != ''").fetchall()
        queued = []
        for user_id, name, at, last, expires, qq, switch_raw in rows:
            done_day, sep, done_at = str(last or "").partition("|")
            if ((done_day == day and (not sep or done_at == at))
                    or clock < at or account_expired(expires)
                    or shutdown_due(user_id)):
                continue
            if not str(qq or "").strip():
                continue
            waiting = conn.execute(
                "SELECT COUNT(*) FROM daily_job "
                "WHERE user_id=? AND kind IN ('daily','pve','fund','guild_camp','camp_reward','camp_print','guild_claim','strike','egg','wargame') "
                "AND status IN ('pending','running')",
                (user_id,)).fetchone()[0]
            if int(waiting or 0) >= 3:
                continue
            daily_wait = conn.execute(
                "SELECT created_at, params FROM daily_job "
                "WHERE user_id=? AND kind='daily' AND status IN ('pending','running') "
                "ORDER BY id DESC LIMIT 1",
                (user_id,)).fetchone()
            if daily_wait:
                created = beijing_ts(daily_wait[0] or "")[:10]
                if created == day:
                    job_at = ""
                    try:
                        queued_params = json.loads(daily_wait[1] or "{}")
                    except ValueError:
                        queued_params = None
                    if isinstance(queued_params, dict):
                        job_at = str(queued_params.get("at") or "")
                    # 手动排的、或就是这一档，记上。改点后旧档还在做，别把新时刻写成已做。
                    if not job_at or job_at == at:
                        conn.execute(
                            "UPDATE app_user SET daily_last=? WHERE id=?",
                            (f"{day}|{at}", user_id))
                continue
            stages = ""
            if switch_raw:
                try:
                    saved = json.loads(switch_raw)
                except ValueError:
                    saved = None
                if isinstance(saved, dict):
                    stages = str(saved.get(_CAMPAIGN_END) or "").strip()
            clean = {"at": at}
            if stages:
                clean["stages"] = stages
            now = now_ts()
            conn.execute(
                "INSERT INTO daily_job(user_id, kind, params, status, detail, created_at, updated_at) "
                "VALUES (?,'daily',?,'pending','',?,?)",
                (user_id, json.dumps(clean, ensure_ascii=False), now, now))
            conn.execute(
                "UPDATE app_user SET daily_last=? WHERE id=?",
                (f"{day}|{at}", user_id))
            queued.append(int(user_id))
            log.info("定时日常：账号 %s 到点 %s，已排队", name, at)
        conn.commit()
    finally:
        conn.close()
    for user_id in enqueue_due_guild_tasks(guild_defaults):
        if user_id not in queued:
            queued.append(user_id)
    for user_id in queued:
        poke_attack(user_id)
    return queued


_GUILD_HOUR_AT = "_公会任务于"
_GUILD_BOARD = "_公会任务内容"
_GUILD_TASK_KEY = "公会任务"
_GUILD_CAMP_TASK = "公会战役"
_GUILD_CAMP_AUTO = "_公会战役自动"


def _switch_blob(raw):
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _guild_switch_on(saved, defaults, key=None) -> bool:
    """没单独存过时跟服务器配置。存过就只认这个账号的开关。"""
    key = key or _GUILD_TASK_KEY
    if key in saved:
        return bool(saved.get(key))
    if isinstance(defaults, dict) and key in defaults:
        return bool(defaults.get(key))
    return False


def _unix_stamp(val) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return 0.0
    if val < 0:
        return 0.0
    return float(val)


def _guild_last_run(qq) -> float:
    """这个攻打号上次看公会任务的时刻。没看过是 0。"""
    from . import daily
    st = daily._load_state(daily.state_path_for_qq(qq))
    return _unix_stamp((st.get("last") or {}).get(_GUILD_TASK_KEY, 0))


def _daily_job_runs_guild(params_raw) -> bool:
    """这一条日常会不会做到公会任务。没写只做，就是整轮，会做到。"""
    try:
        params = json.loads(params_raw or "{}")
    except ValueError:
        return True
    if not isinstance(params, dict):
        return True
    only = params.get("only")
    if isinstance(only, str):
        only = [only]
    if not isinstance(only, list) or not only:
        return True
    return _GUILD_TASK_KEY in {str(item).strip() for item in only}


def enqueue_due_guild_tasks(defaults=None) -> list:
    """给定时日常那一次醒来用，不自己开线程，也不睡到整点。

    公会任务开关开着，并且距上次看过已经满一小时，就再排一次。
    授勋、加强授勋开关开着且今天没满，跟这一轮一起再拨一次。
    定时日常那一轮如果正排着或正在做，它自己会看公会任务，这里不重复排。
    别的日常仍按原来的每天一档，不受这一小时影响。
    """
    if "daily" in LOCKED_DAILY_KINDS or _GUILD_TASK_KEY in LOCKED_DAILY_TASKS:
        return []
    from . import daily
    hour = 3600
    medal_caps = []
    for task in daily.TASKS:
        if task.key == _GUILD_TASK_KEY and task.cooldown_sec:
            hour = int(task.cooldown_sec)
        elif task.key in ("将领授勋", "将领加强授勋"):
            medal_caps.append((task.key, int(task.max_per_day or 1)))
    now = time.time()
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute(
            "SELECT id, username, IFNULL(expires_at,''), IFNULL(attack_qq,''), daily_switch "
            "FROM app_user WHERE IFNULL(attack_qq,'') != ''").fetchall()
        queued = []
        for user_id, name, expires, qq, switch_raw in rows:
            qq = str(qq or "").strip()
            if not qq or account_expired(expires) or shutdown_due(user_id):
                continue
            saved = _switch_blob(switch_raw)
            if not _guild_switch_on(saved, defaults):
                continue
            if now - _guild_last_run(qq) < hour:
                continue
            if now - _unix_stamp(saved.get(_GUILD_HOUR_AT)) < hour:
                continue
            waiting = conn.execute(
                "SELECT COUNT(*) FROM daily_job "
                "WHERE user_id=? AND kind IN ('daily','pve','fund') "
                "AND status IN ('pending','running')",
                (user_id,)).fetchone()[0]
            if int(waiting or 0) >= 3:
                continue
            open_rows = conn.execute(
                "SELECT params FROM daily_job "
                "WHERE user_id=? AND kind='daily' AND status IN ('pending','running')",
                (user_id,)).fetchall()
            if any(_daily_job_runs_guild(row[0]) for row in open_rows):
                continue
            stamp = int(now)
            saved[_GUILD_HOUR_AT] = stamp
            only = [_GUILD_TASK_KEY]
            done = daily._load_state(daily.state_path_for_qq(qq)).get("done") or {}
            for key, cap in medal_caps:
                if key in LOCKED_DAILY_TASKS or not _guild_switch_on(saved, defaults, key):
                    continue
                raw = done.get(key, 0)
                got = raw if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0 else 0
                if got < cap:
                    only.append(key)
            blob = json.dumps({"only": only}, ensure_ascii=False)
            now_text = now_ts()
            conn.execute(
                "INSERT INTO daily_job(user_id, kind, params, status, detail, created_at, updated_at) "
                "VALUES (?,'daily',?,'pending','',?,?)",
                (user_id, blob, now_text, now_text))
            conn.execute(
                "UPDATE app_user SET daily_switch=? WHERE id=?",
                (json.dumps(saved, ensure_ascii=False), int(user_id)))
            queued.append(int(user_id))
            extra = "、".join(key for key in only if key != _GUILD_TASK_KEY)
            if extra:
                log.info("公会任务：账号 %s 满一小时，已排队，并带上 %s", name, extra)
            else:
                log.info("公会任务：账号 %s 满一小时，已排队", name)
        conn.commit()
        for user_id in queued:
            poke_attack(user_id)
        return queued
    finally:
        conn.close()


def guild_camp_friday(now=None) -> str:
    """这一轮公会战役算在哪个周五。周五是当天，周六是前一天，别的日子是空。"""
    now = beijing_now() if now is None else now
    if now.weekday() == 4:
        return now.strftime("%Y-%m-%d")
    if now.weekday() == 5:
        return (now - timedelta(days=1)).strftime("%Y-%m-%d")
    return ""


def guild_camp_friday_fresh(params, now=None) -> bool:
    """没带周五日期的是手动打，照旧。带了的只在这一轮还能做。"""
    if not isinstance(params, dict):
        return True
    friday = str(params.get("friday") or "")
    if not friday:
        return True
    return friday == guild_camp_friday(now)


def _friday_camp_blocking(raw, friday: str) -> bool:
    """已经有一条公会战役占着队。过期的自动单不算，免得挡住这一周。"""
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        return True
    if not isinstance(data, dict):
        return True
    marked = str(data.get("friday") or "")
    if not marked:
        return True
    return marked == friday


def enqueue_due_friday_guild_camp(defaults=None) -> list:
    """周五北京时间 10:10，给这一分钟里游戏还连着、公会战役开关开着的号排一次。

    不给没连上的号排，所以也不会为了这一下把人拉起来。
    每个号一周只排一次，日期记在开关里的 _公会战役自动。
    排上的任务带上这周五的日期。过了这一轮还没做，就结束，不再进攻。
    等级、体力和原来的时间窗仍由公会战役自己判断。
    """
    now = beijing_now()
    if now.weekday() != 4 or now.strftime("%H:%M") != "10:10":
        return []
    friday = now.strftime("%Y-%m-%d")
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "UPDATE daily_job SET status='failed', detail=?, updated_at=? "
            "WHERE kind='guild_camp' AND status='pending' "
            "AND instr(IFNULL(params,''), '\"friday\"')>0 "
            "AND instr(IFNULL(params,''), ?)=0",
            ("这周五的公会战役已经过了", now_ts(), json.dumps(friday)))
        rows = conn.execute(
            "SELECT id, username, IFNULL(expires_at,''), IFNULL(attack_qq,''), daily_switch "
            "FROM app_user WHERE IFNULL(attack_qq,'') != ''").fetchall()
        queued = []
        for user_id, name, expires, qq, switch_raw in rows:
            if (not str(qq or "").strip() or account_expired(expires)
                    or shutdown_due(user_id)):
                continue
            saved = _switch_blob(switch_raw)
            if str(saved.get(_GUILD_CAMP_AUTO) or "") == friday:
                continue
            if not _guild_switch_on(saved, defaults, _GUILD_CAMP_TASK):
                continue
            if not attack_in_keepalive(user_id):
                continue
            waiting = conn.execute(
                "SELECT COUNT(*) FROM daily_job WHERE user_id=? "
                "AND kind IN ('daily','pve','fund','guild_camp','camp_reward','camp_print','guild_claim','strike','egg','wargame',"
                "'wish','soul_token','gift','repair_drop','soul','badge','donate','tribute','train_book','skill_book','stone',"
                "'arena','world') "
                "AND status IN ('pending','running')",
                (user_id,)).fetchone()[0]
            if int(waiting or 0) >= 3:
                continue
            open_rows = conn.execute(
                "SELECT params FROM daily_job WHERE user_id=? AND kind='guild_camp' "
                "AND status IN ('pending','running')",
                (user_id,)).fetchall()
            if any(_friday_camp_blocking(row[0], friday) for row in open_rows):
                continue
            saved[_GUILD_CAMP_AUTO] = friday
            blob = json.dumps({"friday": friday}, ensure_ascii=False)
            now_text = now_ts()
            conn.execute(
                "INSERT INTO daily_job(user_id, kind, params, status, detail, created_at, updated_at) "
                "VALUES (?,'guild_camp',?,'pending','',?,?)",
                (user_id, blob, now_text, now_text))
            conn.execute(
                "UPDATE app_user SET daily_switch=? WHERE id=?",
                (json.dumps(saved, ensure_ascii=False), int(user_id)))
            queued.append(int(user_id))
            log.info("公会战役：账号 %s 周五 10:10 还在线，已排队", name)
        conn.commit()
        for user_id in queued:
            poke_attack(user_id)
        return queued
    finally:
        conn.close()


def _clean_guild_board(raw):
    """页面用的公会任务快照。没读过或写坏了返回 None，不编任务。"""
    if not isinstance(raw, dict):
        return None
    finish = raw.get("finish")
    cap = raw.get("cap")
    if isinstance(finish, bool) or not isinstance(finish, int) or finish < 0:
        return None
    if isinstance(cap, bool) or not isinstance(cap, int) or cap <= 0:
        return None
    tasks = []
    for row in raw.get("tasks") or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        state = str(row.get("state") or "")
        if not name or state not in ("进行中", "等队友", "可领奖", "已领奖"):
            continue
        star = row.get("star")
        if isinstance(star, bool) or not isinstance(star, int) or star <= 0:
            star = 0
        tasks.append({
            "name": name,
            "star": star,
            "state": state,
            "progress": str(row.get("progress") or ""),
            "detail": str(row.get("detail") or ""),
        })
    return {
        "finish": finish,
        "cap": cap,
        "reward": raw.get("reward") is True,
        "read_at": str(raw.get("read_at") or ""),
        "tasks": tasks,
    }


def guild_task_board(user_id: int):
    """这个登录账号上次读到的公会任务。没读过返回 None。"""
    conn = connect(readonly=True)
    try:
        saved = _saved_daily_switches(conn, user_id) or {}
    finally:
        conn.close()
    return _clean_guild_board(saved.get(_GUILD_BOARD))


_GUILD_ACCEPT = "_公会任务接受"


def guild_task_accept(user_id: int) -> list:
    """这个账号要接受的任务编号。没记过就用默认的 4 星、5 星。"""
    conn = connect(readonly=True)
    try:
        saved = _saved_daily_switches(conn, user_id) or {}
    finally:
        conn.close()
    raw = saved.get(_GUILD_ACCEPT)
    from .guild import guild_accept_default, guild_task_catalog
    known = {star["id"] for group in guild_task_catalog() for star in group["stars"]}
    if not isinstance(raw, list):
        return guild_accept_default()
    out = []
    for item in raw:
        if isinstance(item, bool) or not isinstance(item, int) or item not in known:
            continue
        if item not in out:
            out.append(item)
    return out


def set_guild_task_accept(user_id: int, ids) -> str:
    """记下要接受的任务编号。空列表表示一个都不接。成功返回空字符串。"""
    from .guild import guild_task_catalog
    known = {star["id"] for group in guild_task_catalog() for star in group["stars"]}
    if not isinstance(ids, list):
        return "要给出任务列表"
    picked = []
    for item in ids:
        if isinstance(item, bool):
            return "没有这项任务"
        if isinstance(item, str) and item.strip().isdigit():
            item = int(item.strip())
        if not isinstance(item, int) or item not in known:
            return "没有这项任务"
        if item not in picked:
            picked.append(item)
    picked.sort()
    conn = connect()
    try:
        saved = _saved_daily_switches(conn, user_id) or {}
        saved[_GUILD_ACCEPT] = picked
        cur = conn.execute(
            "UPDATE app_user SET daily_switch=? WHERE id=?",
            (json.dumps(saved, ensure_ascii=False), int(user_id)))
        conn.commit()
        if cur.rowcount != 1:
            return "账号不存在"
        return ""
    finally:
        conn.close()


def save_guild_task_board(user_id: int, board) -> None:
    """记下这次公会任务面板。跟每小时的时刻记在同一份开关里。"""
    user_id = int(user_id or 0)
    cleaned = _clean_guild_board(board)
    if user_id <= 0 or cleaned is None:
        return
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT id FROM app_user WHERE id=?", (user_id,)).fetchone()
        if not row:
            conn.rollback()
            return
        saved = _saved_daily_switches(conn, user_id) or {}
        saved[_GUILD_BOARD] = cleaned
        conn.execute(
            "UPDATE app_user SET daily_switch=? WHERE id=?",
            (json.dumps(saved, ensure_ascii=False), user_id))
        conn.commit()
    finally:
        conn.close()


def enqueue_due_modo_orders() -> list:
    """到点且这一档今天还没排过的账号，排一条刷摩多。返回刚排上的 user_id。

    这一单结束后续领一次国家宝箱。两条攻打订单都占着时先不记已做，下一轮再试。
    """
    if "modo" in LOCKED_DAILY_KINDS:
        return []
    clock = beijing_clock()
    day = beijing_day()
    conn = connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT id, username, modo_at, IFNULL(modo_last,''), IFNULL(expires_at,''), "
            "IFNULL(attack_qq,''), IFNULL(modo_cards,0) "
            "FROM app_user WHERE IFNULL(modo_at,'') != ''").fetchall()
    finally:
        conn.close()
    queued = []
    for user_id, name, at, last, expires, qq, cards in rows:
        done_day, sep, done_at = str(last or "").partition("|")
        if ((done_day == day and (not sep or done_at == at))
                or clock < at or account_expired(expires)
                or shutdown_due(user_id)):
            continue
        if not str(qq or "").strip():
            continue
        err = add_modo_order(user_id, cards, scheduled=True)
        if err == "最多同时两条攻打订单":
            continue
        if err:
            log.info("定时刷摩多：账号 %s 没排上：%s", name, err)
            continue
        conn = connect()
        try:
            conn.execute(
                "UPDATE app_user SET modo_last=? WHERE id=?",
                (f"{day}|{at}", int(user_id)))
            conn.commit()
        finally:
            conn.close()
        queued.append(int(user_id))
        log.info("定时刷摩多：账号 %s 到点 %s，已排队，刷完再领国家宝箱", name, at)
    return queued


def set_campaign_stages(user_id: int, raw) -> str:
    """记下征战终点。空的表示清除。成功返回空字符串。"""
    text = str(raw or "").strip()
    if len(text) > 80:
        return "关卡名单太长"
    if text:
        from . import pve
        try:
            end = pve.end_stage(text)
        except ValueError as exc:
            return str(exc)
        if not end:
            return "关卡名单是空的"
    conn = connect()
    try:
        saved = _saved_daily_switches(conn, user_id) or {}
        if text:
            saved[_CAMPAIGN_END] = text
        else:
            saved.pop(_CAMPAIGN_END, None)
        cur = conn.execute(
            "UPDATE app_user SET daily_switch=? WHERE id=?",
            (json.dumps(saved, ensure_ascii=False), int(user_id)))
        conn.commit()
        if cur.rowcount != 1:
            return "账号不存在"
        return ""
    finally:
        conn.close()


def open_cards_of(user_id: int):
    """这个账号勾选的资源卡物品号。没存过返回 None，调用方用默认全开。"""
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT IFNULL(open_cards,'') FROM app_user WHERE id=?",
            (int(user_id),)).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    text = str(row[0] or "").strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return data if isinstance(data, list) else None


def _saved_id_list(user_id: int, column: str):
    """勾选过的物品号。没存过返回 None。column 只能是固定列名。"""
    if column not in ("clean_items", "drop_items"):
        return None
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            f"SELECT IFNULL({column},'') FROM app_user WHERE id=?",
            (int(user_id),)).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    text = str(row[0] or "").strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return data if isinstance(data, list) else None


def _store_id_list(user_id: int, column: str, ids) -> str:
    if column not in ("clean_items", "drop_items"):
        return "没有这个账号"
    user_id = int(user_id or 0)
    if user_id <= 0:
        return "没有这个账号"
    conn = connect()
    try:
        cur = conn.execute(
            f"UPDATE app_user SET {column}=? WHERE id=?",
            (json.dumps(list(ids), ensure_ascii=False), user_id))
        conn.commit()
        if cur.rowcount != 1:
            return "没有这个账号"
    finally:
        conn.close()
    return ""


def clean_items_of(user_id: int):
    """这个账号勾选的清理物品。没存过返回 None，调用方用默认全选。"""
    return _saved_id_list(user_id, "clean_items")


def set_clean_items(user_id: int, ids) -> str:
    """记下要清理的物品。没有这个账号返回原因。"""
    return _store_id_list(user_id, "clean_items", ids)


def drop_items_of(user_id: int):
    """这个账号勾选的摧毁物品。没存过返回 None。"""
    return _saved_id_list(user_id, "drop_items")


def set_drop_items(user_id: int, ids) -> str:
    """记下要摧毁的物品。没有这个账号返回原因。"""
    return _store_id_list(user_id, "drop_items", ids)


def set_open_cards(user_id: int, ids) -> str:
    """记下要开的资源卡。ids 已按面额排好。没有这个账号返回原因。"""
    user_id = int(user_id or 0)
    if user_id <= 0:
        return "没有这个账号"
    conn = connect()
    try:
        cur = conn.execute(
            "UPDATE app_user SET open_cards=? WHERE id=?",
            (json.dumps(list(ids), ensure_ascii=False), user_id))
        conn.commit()
        if cur.rowcount != 1:
            return "没有这个账号"
    finally:
        conn.close()
    return ""


_GUILD_LEVEL = "_公会战役等级"


def guild_camp_level(user_id: int):
    """这个登录账号记下的公会战役敌方等级。没记过返回 None。"""
    conn = connect(readonly=True)
    try:
        saved = _saved_daily_switches(conn, user_id) or {}
    finally:
        conn.close()
    raw = saved.get(_GUILD_LEVEL)
    if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
        return None
    return raw


def set_guild_camp_level(user_id: int, raw) -> str:
    """记下公会战役敌方等级。成功返回空字符串。"""
    text = str(raw if raw is not None else "").strip()
    if not text.isdigit():
        return "等级要是数字"
    level = int(text)
    if level <= 0 or level > 999:
        return "等级要是 1 到 999"
    conn = connect()
    try:
        saved = _saved_daily_switches(conn, user_id) or {}
        saved[_GUILD_LEVEL] = level
        cur = conn.execute(
            "UPDATE app_user SET daily_switch=? WHERE id=?",
            (json.dumps(saved, ensure_ascii=False), int(user_id)))
        conn.commit()
        if cur.rowcount != 1:
            return "账号不存在"
        return ""
    finally:
        conn.close()


def enqueue_daily_job(user_id: int, kind: str, params=None) -> str:
    """排一项日常。成功返回空字符串。只排给这个登录账号绑定的攻打号。"""
    user_id = int(user_id)
    kind = str(kind or "").strip()
    if kind not in DAILY_KIND_LABEL or kind == "chest":
        return "没有这项日常"
    if kind in LOCKED_DAILY_KINDS:
        return RECOVERING_TEXT
    if shutdown_due(user_id):
        return "已定时关闭，不再执行任务"
    if not attack_qq_of(user_id):
        return "还没绑定攻打 QQ"
    params = params if isinstance(params, dict) else {}
    clean = {}
    if kind in ("daily", "pve") and "stages" in params:
        why = set_campaign_stages(user_id, params.get("stages"))
        if why:
            return why
        clean["stages"] = str(params.get("stages") or "").strip()
    elif kind == "fund":
        if params.get("cycle") in (True, 1, "1", "true", "True"):
            raw = params.get("buildings")
            if not isinstance(raw, list) or not raw:
                return "没有要循环的建筑"
            buildings = []
            seen = set()
            for item in raw:
                name = ""
                raw_id = item
                if isinstance(item, dict):
                    raw_id = item.get("id")
                    name = str(item.get("name") or "").strip()[:16]
                try:
                    building = int(str(raw_id).strip())
                except (TypeError, ValueError):
                    return "建筑要是数字"
                if building <= 0:
                    return "要填建筑 ID"
                if building in seen:
                    continue
                seen.add(building)
                buildings.append({"id": building, "name": name})
            if not buildings:
                return "没有要循环的建筑"
            clean["cycle"] = True
            clean["buildings"] = buildings
        else:
            try:
                building = int(str(params.get("building_id") or "").strip())
                times = int(str(params.get("times") or "1").strip())
            except (TypeError, ValueError):
                return "建筑和次数要是数字"
            if building <= 0:
                return "要填建筑 ID"
            if not (1 <= times <= 999):
                return "拨款次数要在 1 到 999"
            clean["building_id"] = building
            clean["times"] = times
    elif kind == "wish":
        try:
            times = int(str(params.get("times") or "1").strip())
        except (TypeError, ValueError):
            return "次数要是数字"
        if not 1 <= times <= 999:
            return "次数要在 1 到 999"
        clean["times"] = times
    elif kind == "soul_token":
        try:
            times = int(str(params.get("times") or "1").strip())
        except (TypeError, ValueError):
            return "次数要是数字"
        if not 1 <= times <= 999:
            return "次数要在 1 到 999"
        clean["times"] = times
    elif kind == "soul":
        try:
            times = int(str(params.get("times") or "1").strip())
        except (TypeError, ValueError):
            return "次数要是数字"
        if not 1 <= times <= 999:
            return "次数要在 1 到 999"
        clean["times"] = times
    elif kind == "train_book":
        if params.get("all") in (True, 1, "1", "true", "True"):
            clean["all"] = True
        else:
            try:
                count = int(str(params.get("count") or "1").strip())
            except (TypeError, ValueError):
                return "本数要是数字"
            if not 1 <= count <= 999:
                return "本数要在 1 到 999"
            clean["count"] = count
    elif kind == "skill_book":
        try:
            level = int(str(params.get("level") or "").strip())
        except (TypeError, ValueError):
            return "等级要是数字"
        if not 1 <= level <= 10:
            return "等级要在 1 到 10"
        clean["level"] = level
    elif kind == "stone":
        try:
            times = int(str(params.get("times") or "1").strip())
        except (TypeError, ValueError):
            return "次数要是数字"
        if not 1 <= times <= 999:
            return "次数要在 1 到 999"
        clean["times"] = times
    elif kind == "tribute":
        from .bag_clean import default_ids
        raw = clean_items_of(user_id) or default_ids()
        clean["ids"] = raw
    elif kind in ("blast", "haoyin", "admiral", "admiral10", "agent10", "box_mid", "box_high"):
        try:
            count = int(str(params.get("count") or "").strip())
        except (TypeError, ValueError):
            return "数量要是数字"
        if kind in ("haoyin", "admiral", "admiral10", "agent10", "box_mid", "box_high"):
            if not (1 <= count <= 99999):
                return "数量要在 1 到 99999"
            if kind in ("admiral10", "agent10", "box_mid", "box_high") and count < 10:
                return "十连至少要 10 张" if kind in ("admiral10", "agent10") else "十连至少要 10 个"
        elif not (1 <= count <= 399):
            return "数量要在 1 到 399"
        clean["count"] = count
    elif kind in ("pick_general", "pick_staff", "pick_lab", "pick_auto", "lab50", "lab10", "plant50", "auto50"):
        try:
            count = int(str(params.get("count") or "").strip())
        except (TypeError, ValueError):
            return "数量要是数字"
        if kind in ("lab50", "lab10", "plant50", "auto50"):
            if not (1 <= count <= 999):
                return "次数要在 1 到 999"
        elif not (1 <= count <= 99999):
            return "数量要在 1 到 99999"
        clean["count"] = count
    elif kind == "cards":
        from . import fund
        raw = params.get("ids")
        if raw is None:
            raw = open_cards_of(user_id)
        if raw is None:
            raw = fund.default_resource_ids()
        ids, why = fund.normalize_resource_ids(raw)
        if why:
            return why
        why = set_open_cards(user_id, ids)
        if why:
            return why
        clean["ids"] = ids
    elif kind == "clean":
        from . import bag_clean
        raw = params.get("ids")
        if raw is None:
            raw = clean_items_of(user_id)
        if raw is None:
            raw = bag_clean.default_ids()
        ids, why = bag_clean.normalize_ids(raw)
        if why:
            return why
        why = set_clean_items(user_id, ids)
        if why:
            return why
        clean["ids"] = ids
    elif kind == "drop":
        from . import bag_clean
        raw = params.get("ids")
        if raw is None:
            raw = drop_items_of(user_id)
        if raw is None:
            raw = bag_clean.default_drop_ids()
        ids, why = bag_clean.normalize_drop_ids(raw)
        if why:
            return why
        why = set_drop_items(user_id, ids)
        if why:
            return why
        clean["ids"] = ids
    elif kind == "factory":
        from . import repair
        try:
            count = int(str(params.get("count") or "").strip())
            army = int(str(params.get("army") or "").strip())
        except (TypeError, ValueError):
            return "兵种和数量要是数字"
        if army not in repair.TANKS:
            return "兵种不是战车"
        if not (1 <= count <= 399):
            return "数量要在 1 到 399"
        clean["count"] = count
        clean["army"] = army
    elif kind == "wargame":
        action = str(params.get("action") or "list").strip()
        if action not in ("list", "attack", "retreat"):
            return "没有这项"
        clean["action"] = action
        if action == "retreat":
            try:
                sid = int(str(params.get("site_id") or "0").strip() or "0")
            except (TypeError, ValueError):
                return "场地不对"
            if sid < 0:
                return "场地不对"
            clean["site_id"] = sid
        elif action == "attack":
            try:
                sid = int(str(params.get("site_id") or "").strip())
            except (TypeError, ValueError):
                return "场地不对"
            uid = str(params.get("uid") or "").strip()
            if sid <= 0 or not uid or len(uid) > 64:
                return "要选一个有人的演习场"
            try:
                power = int(params.get("power") or 0)
            except (TypeError, ValueError):
                power = 0
            clean["site_id"] = sid
            clean["uid"] = uid
            clean["name"] = str(params.get("name") or "").strip()[:32]
            clean["power"] = power if power > 0 else 0
    elif kind in ("arena", "world"):
        action = str(params.get("action") or "list").strip()
        if action not in ("list", "attack"):
            return "没有这项"
        clean["action"] = action
        if action == "attack":
            try:
                rank = int(str(params.get("rank") or "").strip())
            except (TypeError, ValueError):
                return "名次不对"
            uid = str(params.get("uid") or "").strip()
            if rank < 0 or rank > 1_000_000 or not uid or len(uid) > 64:
                return "要选一个可挑战的人"
            clean["rank"] = rank
            clean["uid"] = uid
            clean["name"] = str(params.get("name") or "").strip()[:32]
    elif kind == "find_uid":
        uid = str(params.get("uid") or "").strip()
        if not uid.isdigit() or len(uid) > 32:
            return "UID 要是数字"
        clean["uid"] = uid
    conn = connect()
    try:
        if kind in _BASE_LANE:
            waiting = conn.execute(
                "SELECT COUNT(*) FROM daily_job WHERE user_id=? AND kind=? "
                "AND status IN ('pending','running')",
                (user_id, kind)).fetchone()[0]
        else:
            waiting = conn.execute(
                "SELECT COUNT(*) FROM daily_job WHERE user_id=? "
                "AND kind IN ('daily','pve','fund','guild_camp','camp_reward','camp_print','guild_claim','strike','egg','wargame','wish','soul_token','gift','repair_drop','soul','badge','donate','tribute','train_book','skill_book','stone','find_uid','arena','world') AND status IN ('pending','running')",
                (user_id,)).fetchone()[0]
        if int(waiting or 0) >= 3:
            return "还有没做完的，先等这几项"
        now = now_ts()
        conn.execute(
            "INSERT INTO daily_job(user_id, kind, params, status, detail, created_at, updated_at) "
            "VALUES (?,?,?,'pending','',?,?)",
            (user_id, kind, json.dumps(clean, ensure_ascii=False), now, now))
        conn.commit()
        poke_attack(user_id)
        return ""
    finally:
        conn.close()


def release_running_daily(detail="编队任务中，这项先停下") -> None:
    """正在做的日常放回排队。编队任务占着这个号时用，结束后再领。"""
    job_id = int(getattr(_attack_local, "daily_job", 0) or 0)
    if not job_id:
        return
    conn = connect()
    try:
        conn.execute(
            "UPDATE daily_job SET status='pending', ready_at='', detail=?, updated_at=? "
            "WHERE id=? AND status='running'",
            (_job_detail(detail), now_ts(), job_id))
        conn.commit()
    finally:
        conn.close()


def claim_daily_job(kinds=None):
    """领这个攻打 QQ 上最早的一条日常。没有就返回 None。到点关闭的账号不领。

    kinds 给定时只领这些项目，基地战、国战和日常才能各领各的。
    编队任务进行或暂停时，已加入的号不领自己的日常。
    """
    ids = [i for i in executable_users() if not squad_holds(i)]
    if not ids:
        return None
    slot = ",".join("?" * len(ids))
    now = now_ts()
    args = list(ids)
    args.append(now)
    kind_sql = ""
    if kinds:
        kind_sql = " AND kind IN (" + ",".join("?" * len(kinds)) + ")"
        args.extend(str(k) for k in kinds)
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT id, kind, params, user_id FROM daily_job "
            "WHERE user_id IN (" + slot + ") AND status='pending' "
            "AND IFNULL(ready_at,'')<=?"
            + kind_sql + " ORDER BY id LIMIT 1",
            tuple(args)).fetchone()
        if not row:
            conn.rollback()
            return None
        conn.execute(
            "UPDATE daily_job SET status='running', ready_at='', updated_at=? WHERE id=?",
            (now, row[0]))
        conn.commit()
    finally:
        conn.close()
    try:
        params = json.loads(row[2] or "{}")
    except ValueError:
        params = {}
    if not isinstance(params, dict):
        params = {}
    return {"id": int(row[0]), "kind": str(row[1] or ""), "params": params,
            "user_id": int(row[3])}


def _job_detail(detail: str) -> str:
    """说明里的换行留着，同一行里的多余空白收掉。"""
    text = str(detail or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [" ".join(line.split()) for line in text.split("\n")]
    return "\n".join(line for line in lines if line)[:4000]


def touch_daily_job(job_id: int, detail: str) -> None:
    """日常还在做。把当前结果写进说明，状态仍是正在做。"""
    text = _job_detail(detail)
    if not text:
        return
    conn = connect()
    try:
        conn.execute(
            "UPDATE daily_job SET detail=?, updated_at=? WHERE id=? AND status='running'",
            (text, now_ts(), int(job_id)))
        conn.commit()
    finally:
        conn.close()


def defer_daily_job(job_id: int, delay: float, detail: str, params: dict) -> None:
    """先放回排队。delay 秒后再领，已经造完的数量写在 params 里。"""
    delay = max(1.0, float(delay or 0))
    ready = (datetime.now(timezone.utc) + timedelta(seconds=delay)).strftime(
        "%Y-%m-%dT%H:%M:%SZ")
    text = _job_detail(detail)
    blob = json.dumps(params if isinstance(params, dict) else {}, ensure_ascii=False)
    conn = connect()
    try:
        conn.execute(
            "UPDATE daily_job SET status='pending', detail=?, params=?, "
            "ready_at=?, updated_at=? WHERE id=? AND status='running'",
            (text, blob, ready, now_ts(), int(job_id)))
        conn.commit()
    finally:
        conn.close()


def finish_daily_job(job_id: int, status: str, detail: str) -> None:
    status = "done" if status == "done" else "failed"
    text = _job_detail(detail)
    conn = connect()
    try:
        conn.execute(
            "UPDATE daily_job SET status=?, detail=?, updated_at=? "
            "WHERE id=? AND status='running'",
            (status, text, now_ts(), int(job_id)))
        conn.commit()
    finally:
        conn.close()


def set_running_daily(job_id: int) -> None:
    """这条线程正在做的日常。关停后 daily_job_stopped 变成真。"""
    _attack_local.daily_job = int(job_id or 0)


def running_daily_id() -> int:
    return int(getattr(_attack_local, "daily_job", 0) or 0)


def daily_job_stopped() -> bool:
    """网页已经关停当前这项。没有正在做的日常时不算停。"""
    job_id = int(getattr(_attack_local, "daily_job", 0) or 0)
    if not job_id:
        return False
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT status FROM daily_job WHERE id=?", (job_id,)).fetchone()
    finally:
        conn.close()
    if not row:
        return True
    return str(row[0] or "") != "running"


def cancel_daily_job(user_id: int, job_id: int) -> str:
    """手动关停这一项。正在做的会在下一轮动作里停手。已经结束的不动。"""
    user_id = int(user_id)
    job_id = int(job_id)
    conn = connect()
    try:
        row = conn.execute(
            "SELECT status FROM daily_job WHERE id=? AND user_id=?",
            (job_id, user_id)).fetchone()
        if not row:
            return "没有这项日常"
        if str(row[0] or "") not in ("pending", "running"):
            return "这项日常已经结束"
        conn.execute(
            "UPDATE daily_job SET status='ended', detail=?, updated_at=? "
            "WHERE id=? AND user_id=? AND status IN ('pending','running')",
            ("已手动关停", now_ts(), job_id, user_id))
        conn.commit()
        log.info("登录账号 %s 关停日常 %s", username_of(user_id), job_id)
        return ""
    finally:
        conn.close()


def resume_daily_jobs() -> None:
    """线程重新拉起。每日任务可以再做，次数闸门会挡住已经领过的。拨款和征战不自动重做。"""
    ids = attack_context_users()
    if not ids:
        return
    now = now_ts()
    slot = ",".join("?" * len(ids))
    conn = connect()
    try:
        conn.execute(
            "UPDATE daily_job SET status='pending', updated_at=? "
            "WHERE user_id IN (" + slot + ") AND kind='daily' AND status='running'",
            (now, *ids))
        conn.execute(
            "UPDATE daily_job SET status='failed', detail=?, updated_at=? "
            "WHERE user_id IN (" + slot + ") AND kind!='daily' AND status='running'",
            ("进程中断，请再点一次", now, *ids))
        conn.commit()
    finally:
        conn.close()


def list_daily_jobs(user_id: int, limit: int = 2, kind: str = "") -> list:
    """kind 为空时不带基地战和活动助手。kind 为 base 或 activity 时只带那一块。"""
    conn = connect(readonly=True)
    try:
        if kind == "activity":
            slot = ",".join("?" * len(_ACTIVITY_JOB_KINDS))
            rows = conn.execute(
                "SELECT id, kind, status, detail, created_at FROM daily_job "
                "WHERE user_id=? AND id IN ("
                "SELECT MAX(id) FROM daily_job "
                "WHERE user_id=? AND kind IN (" + slot + ") GROUP BY kind) "
                "ORDER BY id DESC",
                (int(user_id), int(user_id), *_ACTIVITY_JOB_KINDS)).fetchall()
        elif kind == "base":
            slot = ",".join("?" * len(_BASE_JOB_KINDS))
            rows = conn.execute(
                "SELECT id, kind, status, detail, created_at FROM daily_job "
                "WHERE user_id=? AND kind IN (" + slot + ") "
                "ORDER BY id DESC LIMIT ?",
                (int(user_id), *_BASE_JOB_KINDS, int(limit))).fetchall()
        elif kind:
            rows = conn.execute(
                "SELECT id, kind, status, detail, created_at FROM daily_job "
                "WHERE user_id=? AND kind=? ORDER BY id DESC LIMIT ?",
                (int(user_id), kind, int(limit))).fetchall()
        else:
            skip = _BASE_JOB_KINDS + _ACTIVITY_JOB_KINDS
            slot = ",".join("?" * len(skip))
            rows = conn.execute(
                "SELECT id, kind, status, detail, created_at FROM daily_job "
                "WHERE user_id=? AND kind NOT IN (" + slot + ") "
                "ORDER BY id DESC LIMIT ?",
                (int(user_id), *skip, int(limit))).fetchall()
    finally:
        conn.close()
    from . import daily
    from .fund import brief_fund_detail
    out = []
    for row in rows:
        detail = daily.display_job_detail(row[2], row[3] or "")
        if row[1] == "fund":
            detail = brief_fund_detail(detail)
        out.append({
            "id": int(row[0]),
            "kind": row[1],
            "label": DAILY_KIND_LABEL.get(row[1], row[1]),
            "status": _DAILY_STATUS.get(row[2], row[2]),
            "detail": detail,
            "created_at": beijing_ts(row[4]) if row[4] else "",
        })
    return out


def attack_order_open() -> bool:
    """还有没打完的订单。攻打进程看这个 QQ 上的登录账号。网页没绑定时看全部，用来决定要不要拉起。"""
    raw = attack_context_users()
    ids = executable_users(raw)
    conn = connect(readonly=True)
    try:
        if raw and not ids:
            return False
        if ids:
            slot = ",".join("?" * len(ids))
            row = conn.execute(
                "SELECT 1 FROM atk_order WHERE user_id IN (" + slot + ") "
                "AND status IN ('pending','running') LIMIT 1",
                tuple(ids)).fetchone()
        else:
            row = conn.execute(
                "SELECT 1 FROM atk_order WHERE status IN ('pending','running') LIMIT 1"
            ).fetchone()
        return row is not None
    finally:
        conn.close()


def attack_order_ready() -> bool:
    """有可以马上领的攻打订单。编队任务占着的号先不算，那些单还不能领。"""
    ids = [i for i in executable_users() if not squad_holds(i)]
    if not ids:
        return False
    slot = ",".join("?" * len(ids))
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT 1 FROM atk_order WHERE user_id IN (" + slot + ") "
            "AND status IN ('pending','running') LIMIT 1",
            tuple(ids)).fetchone()
        return row is not None
    finally:
        conn.close()


def requeue_running_orders() -> None:
    """拿到攻打号之后调用。标着正在打的是上一轮进程留下的，改回排队。同一个 QQ 上的单都改。"""
    ids = attack_context_users()
    if not ids:
        return
    slot = ",".join("?" * len(ids))
    conn = connect()
    try:
        conn.execute(
            "UPDATE atk_order SET status='pending', updated_at=? "
            "WHERE status='running' AND user_id IN (" + slot + ") AND IFNULL(auto,0)=0",
            (now_ts(), *ids))
        conn.commit()
    finally:
        conn.close()


def requeue_blocked_orders() -> None:
    """等通路的订单改回排队。只在挂机已经结束、线程要重新领单时用。"""
    ids = attack_context_users()
    if not ids:
        return
    slot = ",".join("?" * len(ids))
    conn = connect()
    try:
        cur = conn.execute(
            "UPDATE atk_order SET status='pending', updated_at=? "
            "WHERE status='blocked' AND user_id IN (" + slot + ") AND IFNULL(auto,0)=0",
            (now_ts(), *ids))
        conn.commit()
        if cur.rowcount:
            who = "、".join(username_of(i) for i in ids)
            log.info("登录账号 %s 的攻打线程要继续，%d 条等通路的订单改回排队",
                     who, cur.rowcount)
    finally:
        conn.close()


def skip_unfinished_auto(user_id: int) -> int:
    """自动锁敌没打完的单直接结束。正在排队、还没领的留给下一次触发。"""
    user_id = int(user_id or 0)
    if not user_id:
        return 0
    conn = connect()
    try:
        cur = conn.execute(
            "UPDATE atk_order SET status='failed', "
            "reason=CASE WHEN TRIM(IFNULL(reason,''))!='' THEN reason "
            "ELSE '没打完，等下一次索敌' END, updated_at=? "
            "WHERE user_id=? AND IFNULL(auto,0)=1 AND status IN ('blocked','running')",
            (now_ts(), user_id))
        conn.commit()
        if cur.rowcount:
            log.info("登录账号 %s 有 %d 条自动锁敌没打完，已跳过，等下一次触发",
                     username_of(user_id), cur.rowcount)
        return int(cur.rowcount or 0)
    finally:
        conn.close()


def resume_stranded_orders() -> None:
    """线程拉起来接着干。自动锁敌没打完的跳过；手动单改回排队。"""
    for user_id in attack_context_users():
        skip_unfinished_auto(user_id)
    requeue_running_orders()
    if not attack_hold_on():
        requeue_blocked_orders()


def reopen_interrupted_order(order_id: int) -> None:
    """被超级强攻打断的这一单放回排队。已经打完或手动停的不动。"""
    order_id = int(order_id or 0)
    if not order_id:
        return
    conn = connect()
    try:
        row = conn.execute(
            "SELECT user_id, status FROM atk_order WHERE id=?",
            (order_id,)).fetchone()
        if not row or str(row[1] or "") not in ("running", "failed"):
            return
        conn.execute(
            "UPDATE atk_order SET status='pending', reason=?, updated_at=? "
            "WHERE id=? AND status IN ('running','failed')",
            ("被超级强攻打断，重新登录后再打", now_ts(), order_id))
        conn.commit()
        user_id = int(row[0] or 0)
    finally:
        conn.close()
    if user_id:
        mark_attack_resume(user_id)
        log.info("订单 %s 被超级强攻打断，放回排队，重新登录后再打", order_id)


def reopen_interrupted_daily(job_id: int) -> None:
    """被超级强攻打断的这项日常放回排队。已经做完的不动。"""
    job_id = int(job_id or 0)
    if not job_id:
        return
    conn = connect()
    try:
        row = conn.execute(
            "SELECT user_id, status FROM daily_job WHERE id=?",
            (job_id,)).fetchone()
        if not row or str(row[1] or "") not in ("running", "failed"):
            return
        conn.execute(
            "UPDATE daily_job SET status='pending', ready_at='', detail=?, "
            "updated_at=? WHERE id=? AND status IN ('running','failed')",
            ("被超级强攻打断，重新登录后再做", now_ts(), job_id))
        conn.commit()
        user_id = int(row[0] or 0)
    finally:
        conn.close()
    if user_id:
        mark_attack_resume(user_id)
        log.info("日常 %s 被超级强攻打断，放回排队，重新登录后再做", job_id)


def claim_attack_order(city_id=None, auto_only=False):
    """领这个攻打 QQ 上最新的一条排队订单。后提交的优先。没绑上的账号不领。

    city_id 有值时只领这座城的。auto_only 只领自动索敌，不领摩多。
    编队任务进行或暂停时，已加入的号不领自己的订单。
    """
    ids = [i for i in executable_users() if not squad_holds(i)]
    if not ids:
        return None
    try:
        want_city = int(city_id or 0)
    except (TypeError, ValueError):
        want_city = 0
    slot = ",".join("?" * len(ids))
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        now = now_ts()
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=20)).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
        conn.execute(
            "UPDATE atk_order SET status='failed', "
            "reason=CASE WHEN TRIM(IFNULL(reason,''))!='' THEN reason "
            "ELSE '没打完，等下一次索敌' END, updated_at=? "
            "WHERE status='running' AND user_id IN (" + slot + ") "
            "AND updated_at<? AND IFNULL(auto,0)=1",
            (now, *ids, cutoff))
        conn.execute(
            "UPDATE atk_order SET status='pending', updated_at=? "
            "WHERE status='running' AND user_id IN (" + slot + ") "
            "AND updated_at<? AND IFNULL(auto,0)=0",
            (now, *ids, cutoff))
        extra = ""
        args = list(ids)
        if want_city > 0:
            extra += "AND o.city_id=? "
            args.append(want_city)
        if auto_only:
            extra += "AND IFNULL(o.auto,0)=1 AND IFNULL(o.kind,'')!=? "
            args.append("modo")
        while True:
            row = conn.execute(
                "SELECT o.id, o.city_id, IFNULL(o.uid,''), IFNULL(u.tier,'初级'), "
                "IFNULL(u.expires_at,''), IFNULL(o.auto,0), o.card_max, IFNULL(o.kind,''), "
                "o.user_id, o.beats "
                "FROM atk_order o JOIN app_user u ON u.id=o.user_id "
                "WHERE o.status='pending' AND o.user_id IN (" + slot + ") "
                + extra +
                "ORDER BY o.id DESC LIMIT 1",
                tuple(args)).fetchone()
            if not row:
                conn.commit()
                return None
            owner = int(row[8])
            if account_expired(row[4]) or (str(row[7] or "") != "modo" and not attack_tier(row[3])):
                conn.execute(
                    "UPDATE atk_order SET status='failed', reason=?, updated_at=? WHERE id=?",
                    ("订阅档不够或账号已过期", now, row[0]))
                continue
            uid = str(row[2] or "").strip()
            if bool(row[5]) and uid and str(row[7] or "") != "modo":
                if _lock_gone_on(conn, owner, int(row[1]), uid):
                    conn.execute(
                        "UPDATE atk_order SET status='failed', reason=?, updated_at=? "
                        "WHERE id=? AND status='pending'",
                        ("已不在这座城，等下次出现再打", now, row[0]))
                    conn.execute(
                        "UPDATE watch_sub SET last_present=0, lock_sent=0 "
                        "WHERE city_id=? AND uid=? "
                        "AND (last_present IS NULL OR last_present!=0 "
                        "OR IFNULL(lock_sent,0)!=0)",
                        (int(row[1]), uid))
                    log.info("登录账号 %s 排队的自动锁敌 UID %s 已不在城 %s，跳过",
                             username_of(owner), uid, row[1])
                    continue
            cur = conn.execute(
                "UPDATE atk_order SET status='running', updated_at=? "
                "WHERE id=? AND status='pending'",
                (now, row[0]))
            conn.commit()
            if cur.rowcount != 1:
                return None
            beats = row[9]
            return {"id": row[0], "city_id": row[1], "uid": row[2], "auto": bool(row[5]),
                    "cards": None if row[6] is None else int(row[6]),
                    "kind": str(row[7] or ""), "user_id": owner,
                    "beats": 0 if beats is None else int(beats)}
    finally:
        conn.close()


def claim_named_order(user_id: int, city_id: int, uid: str = "") -> dict:
    """领这个账号这座城、这个 UID 的一条排队订单。编队任务里也能领。没领到返回空。"""
    user_id = int(user_id or 0)
    try:
        city_id = int(city_id or 0)
    except (TypeError, ValueError):
        return {}
    uid = str(uid or "").strip()
    if user_id <= 0 or city_id <= 0 or not attack_tier(user_tier(user_id)):
        return {}
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        now = now_ts()
        row = conn.execute(
            "SELECT id, city_id, IFNULL(uid,''), IFNULL(auto,0), card_max, "
            "IFNULL(kind,''), user_id, beats FROM atk_order "
            "WHERE user_id=? AND city_id=? AND IFNULL(uid,'')=? AND status='pending' "
            "ORDER BY id DESC LIMIT 1",
            (user_id, city_id, uid)).fetchone()
        if not row:
            conn.commit()
            return {}
        cur = conn.execute(
            "UPDATE atk_order SET status='running', updated_at=? "
            "WHERE id=? AND status='pending'",
            (now, row[0]))
        conn.commit()
        if cur.rowcount != 1:
            return {}
        beats = row[7]
        return {
            "id": row[0], "city_id": row[1], "uid": row[2], "auto": bool(row[3]),
            "cards": None if row[4] is None else int(row[4]),
            "kind": str(row[5] or ""), "user_id": int(row[6]),
            "beats": 0 if beats is None else int(beats),
        }
    finally:
        conn.close()


def fighting_order_id() -> int:
    """这条线程正在打的订单号。没有就 0。"""
    return int(getattr(_attack_local, "order", 0) or 0)


def note_current_enemy(name="", morale=None, confirmed=False) -> None:
    """正在打的这一单记下当前敌人。清城、索敌都写。写库失败不影响继续打。"""
    order_id = fighting_order_id()
    if order_id and str(name or "").strip():
        remember_order_name(order_id, name)
    if morale is not None:
        note_lock_morale(morale, confirmed=confirmed)


def note_lock_morale(morale, confirmed=False) -> None:
    """正在打时，把敌方当前士气写进说明。清城、索敌都写。写库失败不影响继续打。

    没读到数字就不改。已经记下大于 0 的士气后，城市名单或库里的 0
    不算拿到了敌方士气，留着上次的数。战报里明确读到的 0 才覆盖。
    """
    if isinstance(morale, bool) or not isinstance(morale, int):
        return
    order_id = fighting_order_id()
    if not order_id:
        return
    morale = int(morale)
    try:
        conn = connect()
    except sqlite3.Error:
        return
    try:
        if morale == 0 and not confirmed:
            row = conn.execute(
                "SELECT reason FROM atk_order WHERE id=? AND status='running'",
                (order_id,)).fetchone()
            prev = str(row[0] or "") if row else ""
            head = "敌方士气 "
            if prev.startswith(head):
                tail = prev[len(head):].split("，", 1)[0].strip()
                if tail.isdigit() and int(tail) > 0:
                    return
        conn.execute(
            "UPDATE atk_order SET reason=? WHERE id=? AND status='running'",
            (_with_defeater(f"敌方士气 {morale}"), order_id))
        conn.commit()
    except sqlite3.Error:
        return
    finally:
        conn.close()


def remember_order_name(order_id: int, name: str) -> None:
    """把这一单要打的人的名字留下。人离开城市后，订单仍显示名称。"""
    name = str(name or "").strip()
    if name.startswith("击退"):
        name = name[2:].strip()
    try:
        order_id = int(order_id or 0)
    except (TypeError, ValueError):
        return
    if order_id <= 0 or not name:
        return
    try:
        conn = connect()
    except sqlite3.Error:
        return
    try:
        conn.execute(
            "UPDATE atk_order SET name=? WHERE id=? AND IFNULL(name,'')!=?",
            (name, order_id, name))
        conn.commit()
    except sqlite3.Error:
        return
    finally:
        conn.close()


def note_attack_beats(order_id: int, n: int, name: str = "") -> None:
    """正在打的订单记下已经击退几个人。清城时说明写成「击退 玩家名」。写库失败不影响继续打。"""
    try:
        conn = connect()
    except sqlite3.Error:
        return
    try:
        raw = str(name or "").strip()
        if raw.startswith("击退"):
            raw = raw[2:].strip()
        who = f"击退 {raw}" if raw else ""
        if who:
            conn.execute(
                "UPDATE atk_order SET beats=?, reason=? WHERE id=? AND status='running'",
                (int(n), _with_defeater(who), int(order_id)))
        else:
            conn.execute(
                "UPDATE atk_order SET beats=? WHERE id=? AND status='running'",
                (int(n), int(order_id)))
        conn.commit()
    except sqlite3.Error:
        return
    finally:
        conn.close()


def yield_attack_order(order_id: int) -> bool:
    """冷却空档要先做外层到点的动作。正在打的改回排队，打过的次数留着。

    已经不是正在打的不动。改成功返回 True。
    """
    conn = connect()
    try:
        cur = conn.execute(
            "UPDATE atk_order SET status='pending', updated_at=? "
            "WHERE id=? AND status='running'",
            (now_ts(), int(order_id)))
        conn.commit()
        return cur.rowcount == 1
    finally:
        conn.close()


def defer_attack_order(order_id: int) -> None:
    """暂停时把正在打的单放回排队。继续后会再领。"""
    conn = connect()
    try:
        conn.execute(
            "UPDATE atk_order SET status='pending', reason='', beats=NULL, updated_at=? "
            "WHERE id=? AND status='running'",
            (now_ts(), int(order_id)))
        conn.commit()
    finally:
        conn.close()


def park_attack_order(order_id: int, reason: str = "", beats=None) -> None:
    """有人挡路。订单先停在这里，挂机期间路径通了再接着打。"""
    conn = connect()
    try:
        conn.execute(
            "UPDATE atk_order SET status='blocked', reason=?, beats=?, updated_at=? "
            "WHERE id=? AND status='running'",
            (reason or "", None if beats is None else int(beats),
             now_ts(), int(order_id)))
        conn.commit()
    finally:
        conn.close()


def note_blocked_reason(order_id: int, reason: str) -> None:
    """路径还是不通。把最新的原因写回等通路的订单。"""
    text = str(reason or "").strip()
    if not text:
        return
    conn = connect()
    try:
        conn.execute(
            "UPDATE atk_order SET reason=?, updated_at=? WHERE id=? AND status='blocked'",
            (text, now_ts(), int(order_id)))
        conn.commit()
    finally:
        conn.close()


def next_blocked_order():
    """挂机时要盯的那一单。后提交的优先。不改状态。同一个攻打 QQ 上的都看。"""
    ids = executable_users()
    if not ids:
        return None
    slot = ",".join("?" * len(ids))
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT id, city_id, IFNULL(uid,''), IFNULL(auto,0), card_max, beats, "
            "IFNULL(kind,''), user_id "
            "FROM atk_order WHERE user_id IN (" + slot + ") AND status='blocked' "
            "AND IFNULL(auto,0)=0 ORDER BY id DESC LIMIT 1",
            tuple(ids),
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    return {"id": row[0], "city_id": row[1], "uid": row[2], "auto": bool(row[3]),
            "cards": None if row[4] is None else int(row[4]),
            "beats": 0 if row[5] is None else int(row[5]),
            "kind": str(row[6] or ""), "user_id": int(row[7])}


def take_blocked_order(order_id: int):
    """路径通了，把等通路的订单拿回来接着打。"""
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT id, city_id, IFNULL(uid,''), IFNULL(auto,0), card_max, beats, "
            "IFNULL(kind,''), user_id "
            "FROM atk_order WHERE id=? AND status='blocked'",
            (int(order_id),)).fetchone()
        if not row or shutdown_due(int(row[7])):
            conn.commit()
            return None
        cur = conn.execute(
            "UPDATE atk_order SET status='running', updated_at=? "
            "WHERE id=? AND status='blocked'",
            (now_ts(), int(order_id)))
        conn.commit()
        if cur.rowcount != 1:
            return None
        return {"id": row[0], "city_id": row[1], "uid": row[2], "auto": bool(row[3]),
                "cards": None if row[4] is None else int(row[4]),
                "beats": 0 if row[5] is None else int(row[5]),
                "kind": str(row[6] or ""), "user_id": int(row[7])}
    finally:
        conn.close()


def fail_blocked_orders() -> None:
    """挂机结束了。这个攻打 QQ 上还在等通路的订单记为没打成，原因留着。"""
    ids = attack_context_users()
    if not ids:
        return
    slot = ",".join("?" * len(ids))
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT id FROM atk_order WHERE user_id IN (" + slot + ") AND status='blocked'",
            tuple(ids)).fetchall()
        conn.execute(
            "UPDATE atk_order SET status='failed', updated_at=? "
            "WHERE user_id IN (" + slot + ") AND status='blocked'",
            (now_ts(), *ids))
        conn.commit()
    finally:
        conn.close()
    for (order_id,) in rows:
        _follow_modo_chest(int(order_id), "failed")


def append_order_reason(order_id: int, extra: str) -> None:
    """把后退说明接到已经结束的订单上。连着打完再退时，说明写在最后一单。"""
    extra = " ".join(str(extra or "").split()).strip()
    if not extra:
        return
    try:
        order_id = int(order_id or 0)
    except (TypeError, ValueError):
        return
    if order_id <= 0:
        return
    conn = connect()
    try:
        row = conn.execute(
            "SELECT IFNULL(reason,'') FROM atk_order WHERE id=?",
            (order_id,)).fetchone()
        if not row:
            return
        prev = str(row[0] or "").strip()
        if extra in prev:
            return
        text = extra if not prev else f"{prev}。{extra}"
        conn.execute(
            "UPDATE atk_order SET reason=?, updated_at=? WHERE id=?",
            (text, now_ts(), order_id))
        conn.commit()
    finally:
        conn.close()


def _modo_chest_name(order_id: int) -> str:
    return f"modochest:{int(order_id)}"


def _mark_modo_chest(order_id: int) -> None:
    """这一条刷摩多结束后续领国家宝箱。"""
    if int(order_id or 0) <= 0:
        return
    _upsert_signal(_modo_chest_name(order_id), "1")


def _clear_modo_chest(order_id: int) -> None:
    if int(order_id or 0) <= 0:
        return
    _delete_signal(_modo_chest_name(order_id))


def enqueue_chest_job(user_id: int) -> str:
    """排一次国家宝箱领取。已经有一条没做完的就不再排。成功返回空字符串。"""
    user_id = int(user_id)
    if shutdown_due(user_id):
        return "已定时关闭，不再执行任务"
    if not attack_qq_of(user_id):
        return "还没绑定攻打 QQ"
    conn = connect()
    try:
        who = conn.execute(
            "SELECT IFNULL(expires_at,'') FROM app_user WHERE id=?",
            (user_id,)).fetchone()
        if not who:
            return "没有这个登录账号"
        if account_expired(who[0]):
            return "账号已过期"
        waiting = conn.execute(
            "SELECT 1 FROM daily_job WHERE user_id=? AND kind='chest' "
            "AND status IN ('pending','running')",
            (user_id,)).fetchone()
        if waiting:
            return ""
        now = now_ts()
        conn.execute(
            "INSERT INTO daily_job(user_id, kind, params, status, detail, created_at, updated_at) "
            "VALUES (?,'chest','{}','pending','',?,?)",
            (user_id, now, now))
        conn.commit()
    finally:
        conn.close()
    poke_attack(user_id)
    log.info("登录账号 %s 刷摩多结束，排队领取国家宝箱", username_of(user_id))
    return ""


def _follow_modo_chest(order_id: int, status: str) -> None:
    """定时刷摩多结束后续领国家宝箱。手动关停则不再领。"""
    status = str(status or "")
    if status == "ended":
        _clear_modo_chest(order_id)
        return
    if status not in ("done", "failed"):
        return
    name = _modo_chest_name(order_id)
    if _signal_value(name) != "1":
        return
    _delete_signal(name)
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT user_id, IFNULL(kind,'') FROM atk_order WHERE id=?",
            (int(order_id),)).fetchone()
    finally:
        conn.close()
    if not row or str(row[1] or "") != "modo":
        return
    why = enqueue_chest_job(int(row[0]))
    if why:
        log.info("订单 %s 刷完没排上国家宝箱：%s", order_id, why)


def finish_attack_order(order_id: int, status: str, reason: str = "", beats=None,
                         keep_reason: bool = False) -> None:
    conn = connect()
    try:
        now = now_ts()
        order_id = int(order_id)
        if keep_reason:
            if beats is None:
                cur = conn.execute(
                    "UPDATE atk_order SET status=?, updated_at=? "
                    "WHERE id=? AND status='running'",
                    (status, now, order_id))
            else:
                cur = conn.execute(
                    "UPDATE atk_order SET status=?, beats=?, updated_at=? "
                    "WHERE id=? AND status='running'",
                    (status, int(beats), now, order_id))
        elif beats is None:
            cur = conn.execute(
                "UPDATE atk_order SET status=?, reason=?, updated_at=? "
                "WHERE id=? AND status='running'",
                (status, reason or "", now, order_id))
        else:
            cur = conn.execute(
                "UPDATE atk_order SET status=?, reason=?, beats=?, updated_at=? "
                "WHERE id=? AND status='running'",
                (status, reason or "", int(beats), now, order_id))
        conn.commit()
        changed = cur.rowcount == 1
    finally:
        conn.close()
    if changed:
        _follow_modo_chest(order_id, status)


def cancel_attack_order(user_id: int, order_id: int) -> str:
    """手动关停这一条。正在打的会在下一轮动作里停手。已经结束的不动。"""
    user_id = int(user_id)
    order_id = int(order_id)
    conn = connect()
    try:
        row = conn.execute(
            "SELECT status FROM atk_order WHERE id=? AND user_id=?",
            (order_id, user_id)).fetchone()
        if not row:
            return "没有这条订单"
        if str(row[0] or "") not in ("pending", "running", "blocked", "wait"):
            return "这条订单已经结束"
        conn.execute(
            "UPDATE atk_order SET status='ended', reason=?, updated_at=? "
            "WHERE id=? AND user_id=? AND status IN ('pending','running','blocked','wait')",
            ("已手动关停", now_ts(), order_id, user_id))
        conn.commit()
        _clear_modo_chest(order_id)
        log.info("登录账号 %s 关停订单 %s", username_of(user_id), order_id)
        return ""
    finally:
        conn.close()


def add_watch(user_id: int, city_id: int, uid: str) -> None:
    """记下这个账号要盯的「这座城里有没有这个人」。已有的不改上次状态。"""
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO watch_sub(user_id, city_id, uid, created_at) VALUES (?,?,?,?) "
            "ON CONFLICT(user_id, city_id, uid) DO NOTHING",
            (int(user_id), int(city_id), str(uid).strip(), now_ts()))
        conn.commit()
    finally:
        conn.close()


def remove_watch(user_id: int, city_id: int, uid: str) -> None:
    conn = connect()
    try:
        conn.execute(
            "DELETE FROM watch_sub WHERE user_id=? AND city_id=? AND uid=?",
            (int(user_id), int(city_id), str(uid).strip()))
        conn.commit()
    finally:
        conn.close()


def watch_city_ids() -> list:
    """管理员订阅过的城市。读失败时给空列表，不拖住游戏连接。"""
    try:
        conn = connect(readonly=True, timeout=1)
    except sqlite3.OperationalError:
        return []
    try:
        return [int(r[0]) for r in conn.execute(
            "SELECT DISTINCT s.city_id FROM watch_sub s "
            "JOIN app_user u ON u.id=s.user_id "
            "WHERE IFNULL(u.admin,0)=1 ORDER BY s.city_id")]
    except sqlite3.OperationalError:
        return []
    finally:
        conn.close()


def shown_page(stored):
    """扫描记的页从 0 起。监控敌人上的第几页是它加 1。没记过就是 None。"""
    if stored is None:
        return None
    return int(stored) + 1


def enemy_page(city_id, uid) -> dict:
    """这座城扫描结果里，这个人在第几页。页码和监控敌人用的是同一个算法。"""
    uid = str(uid or "").strip()
    city_id = int(city_id)
    conn = connect(readonly=True)
    try:
        city = conn.execute(
            "SELECT name FROM city WHERE id=?", (city_id,)).fetchone()
        if not city:
            raise ValueError("这座城不在目录里")
        row = conn.execute(
            "SELECT name, page, fetched_at FROM player WHERE city_id=? AND uid=?",
            (city_id, uid)).fetchone()
    finally:
        conn.close()
    out = {
        "city_id": city_id,
        "city_name": city[0] or "",
        "uid": uid,
        "name": "",
        "page": None,
        "seen_at": "",
        "found": False,
    }
    if not row:
        return out
    out["name"] = str(row[0] or "")
    out["page"] = shown_page(row[1])
    out["seen_at"] = beijing_ts(row[2] or "")
    out["found"] = True
    return out


def list_watches(user_id: int) -> list:
    """这个账号的订阅现在在不在。在不在看上一轮扫描记下来的状态。"""
    conn = connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT s.city_id, s.uid, s.created_at, s.last_present, IFNULL(c.name, ''), "
            "COALESCE(NULLIF(TRIM(IFNULL(p.name,'')), ''), "
            "NULLIF(TRIM(IFNULL(s.name,'')), ''), "
            "(SELECT s2.name FROM watch_sub s2 WHERE s2.uid=s.uid "
            "AND TRIM(IFNULL(s2.name,''))!='' LIMIT 1), "
            "(SELECT p2.name FROM player p2 WHERE p2.uid=s.uid "
            "AND TRIM(IFNULL(p2.name,''))!='' "
            "ORDER BY p2.fetched_at DESC LIMIT 1), "
            "(SELECT f.name FROM atk_fail f WHERE f.uid=s.uid "
            "AND TRIM(IFNULL(f.name,''))!='' "
            "ORDER BY f.at DESC LIMIT 1), ''), "
            "p.lvl, p.fetched_at, p.page, "
            "(SELECT MAX(fetched_at) FROM player WHERE city_id=s.city_id), "
            "o.fetched_at, IFNULL(s.lock_skip,0) "
            "FROM watch_sub s "
            "LEFT JOIN city c ON c.id=s.city_id "
            "LEFT JOIN player p ON p.city_id=s.city_id AND p.uid=s.uid "
            "LEFT JOIN city_occupy o ON o.city_id=s.city_id "
            "WHERE s.user_id=? "
            "ORDER BY s.created_at DESC, s.rowid DESC",
            (int(user_id),)).fetchall()
    finally:
        conn.close()
    out = []
    for city_id, uid, created, last, cname, pname, lvl, seen, page, city_seen, occ_seen, lock_skip in rows:
        scanned = [t for t in (city_seen, occ_seen) if t]
        checked = last is not None
        out.append({
            "city_id": int(city_id),
            "city_name": cname,
            "uid": uid,
            "name": pname or "",
            "lvl": lvl,
            "present": checked and int(last) == 1,
            "checked": checked,
            "seen_at": beijing_ts(seen or ""),
            "city_scanned_at": beijing_ts(max(scanned) if scanned else ""),
            "page": shown_page(page),
            "created_at": created,
            "skip": bool(int(lock_skip or 0)),
        })
    return out


def list_watch_counts(user_id: int) -> list:
    """这个账号订阅过的城，每座城最近一次扫描的玩家数量。"""
    conn = connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT DISTINCT s.city_id, IFNULL(c.name,''), o.user_cnt, o.fetched_at "
            "FROM watch_sub s "
            "LEFT JOIN city c ON c.id=s.city_id "
            "LEFT JOIN city_occupy o ON o.city_id=s.city_id "
            "WHERE s.user_id=? "
            "ORDER BY CASE WHEN IFNULL(o.fetched_at,'')='' THEN 1 ELSE 0 END, "
            "o.fetched_at DESC, IFNULL(c.name,''), s.city_id",
            (int(user_id),)).fetchall()
    finally:
        conn.close()
    out = []
    for city_id, name, cnt, at in rows:
        out.append({
            "city_id": int(city_id),
            "city_name": name or "",
            "user_cnt": None if cnt is None else int(cnt),
            "scanned_at": beijing_ts(at or ""),
        })
    return out


def sync_watch(city_id: int, seen_uids, finished: bool) -> list:
    """用这一轮拉到的人更新订阅状态。

    这一轮正常扫完后，没见到的订阅 UID 记成不在线。扫描中断时不改这些 UID。
    push 为真的是刚变成在线，要推送。arm 为真的是自动锁敌该排一条攻打。
    离开只改状态，不推。人离开后，下一次再见到可以再排。
    """
    city_id = int(city_id)
    seen = {str(u).strip() for u in seen_uids if str(u).strip()}
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT s.user_id, s.uid, s.last_present, IFNULL(u.qq_target,''), "
            "IFNULL(u.expires_at,''), IFNULL(u.tier,'初级'), IFNULL(u.auto_lock,0), "
            "IFNULL(s.lock_sent,0), IFNULL(u.admin,0), IFNULL(s.lock_skip,0) "
            "FROM watch_sub s JOIN app_user u ON u.id=s.user_id "
            "WHERE s.city_id=?",
            (city_id,)).fetchall()
        if not rows:
            return []
        cname = conn.execute("SELECT name FROM city WHERE id=?",
                             (city_id,)).fetchone()
        cname = cname[0] if cname else ""
        changes = []
        for user_id, uid, last, qq_target, expires_at, tier, auto_lock, lock_sent, admin, lock_skip in rows:
            if uid in seen:
                now = 1
            elif finished:
                now = 0
            else:
                continue
            name, page = "", None
            nrow = conn.execute(
                "SELECT name, page FROM player WHERE city_id=? AND uid=?",
                (city_id, uid)).fetchone()
            if nrow:
                name = str(nrow[0] or "").strip()
                page = shown_page(nrow[1])
            if name:
                conn.execute(
                    "UPDATE watch_sub SET name=? WHERE uid=? AND IFNULL(name,'')!=?",
                    (name, uid, name))
            just = last is None or int(last) != 1
            sent = int(lock_sent or 0)
            if last is None or int(last) != now or (now == 0 and sent):
                conn.execute(
                    "UPDATE watch_sub SET last_present=?, lock_sent=? "
                    "WHERE user_id=? AND city_id=? AND uid=?",
                    (now, 0 if now == 0 else sent, user_id, city_id, uid))
            if account_expired(expires_at) or not admin:
                continue
            armed = (bool(auto_lock) and high_tier(tier or "") and not shutdown_due(user_id)
                     and not int(lock_skip or 0))
            if now == 1 and just:
                changes.append({
                    "user_id": user_id, "city_id": city_id, "city_name": cname,
                    "uid": uid, "name": name, "page": page, "present": True,
                    "qq_target": qq_target, "tier": tier or "初级",
                    "auto_lock": bool(auto_lock), "push": True, "arm": armed,
                })
            elif now == 1 and armed and not sent:
                changes.append({
                    "user_id": user_id, "city_id": city_id, "city_name": cname,
                    "uid": uid, "name": name, "page": page, "present": True,
                    "qq_target": qq_target, "tier": tier or "初级",
                    "auto_lock": True, "push": False, "arm": True,
                })
        conn.commit()
        return changes
    finally:
        conn.close()


def mark_watch_repelled(city_id, uid) -> None:
    """攻打把这个人从这座城击退了。订阅立刻改成不在，下次再出现可以再排。

    别的城不动。写库失败不影响正在打的那一单。
    """
    if isinstance(city_id, bool):
        return
    try:
        city_id = int(city_id or 0)
    except (TypeError, ValueError):
        return
    uid = str(uid or "").strip()
    if city_id <= 0 or not uid:
        return
    try:
        conn = connect()
        try:
            cur = conn.execute(
                "UPDATE watch_sub SET last_present=0, lock_sent=0 "
                "WHERE city_id=? AND uid=? "
                "AND (last_present IS NULL OR last_present!=0 OR IFNULL(lock_sent,0)!=0)",
                (city_id, uid))
            conn.commit()
            n = cur.rowcount
        finally:
            conn.close()
    except sqlite3.Error:
        return
    if n:
        log.info("击退 uid=%s，城市 %s 的监控改成不在这座城，%d 条", uid, city_id, n)


def list_city_targets(city_id: int, skip_failed=True, exclude_uid=""):
    """这座城里可打的人。skip_failed 时排除 atk_fail 里记过失败的。"""
    city_id = int(city_id)
    skip = set()
    if skip_failed:
        skip |= failed_uids()
    me = str(exclude_uid or "").strip()
    if me:
        skip.add(me)
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT p.uid, p.name, p.city_id, "
            "IFNULL(o.occupy_country, IFNULL(c.country_id, p.country_id)) "
            "FROM player p LEFT JOIN city c ON c.id=p.city_id "
            "LEFT JOIN city_occupy o ON o.city_id=p.city_id "
            "WHERE p.city_id=? AND IFNULL(p.absent,0)=0 "
            "ORDER BY p.fetched_at DESC",
            (city_id,)).fetchall()
    finally:
        conn.close()
    out = []
    seen = set()
    for uid, name, cid, owner in rows:
        uid = str(uid or "").strip()
        if not uid or uid in seen or uid in skip:
            continue
        seen.add(uid)
        out.append({"uid": uid, "name": name or "", "city_id": cid,
                    "city_country": int(owner or 0)})
    return out


def _fail_acct() -> str:
    """当前这条攻打线程的 QQ。失败库按这个号分开。"""
    return attack_context_qq()


def _fail_op_mine(op) -> bool:
    return len(op) >= 2 and op[1] == _fail_acct()


def _fail_wipe_name(acct: str) -> str:
    acct = str(acct or "").strip()
    if not acct.isdigit():
        return ""
    return f"failwipe:{acct}"


def _fail_cut(acct: str, conn=None) -> str:
    """这个攻打 QQ 的战败库在这个时间点被清空。空字符串表示没清过。"""
    name = _fail_wipe_name(acct)
    if not name:
        return ""
    return _signal_value(name, conn=conn)


def _op_ts(op) -> str:
    if not op:
        return ""
    ts = op[-1]
    if isinstance(ts, str) and len(ts) == 20 and ts.endswith("Z"):
        return ts
    return ""


def _op_live(op, cut: str) -> bool:
    """清空时间点之前的内存记录丢掉，避免断开时又写回库里。"""
    if not cut:
        return True
    ts = _op_ts(op)
    if not ts:
        return False
    return ts > cut


def _fail_uid_cuts(acct: str, conn=None) -> dict:
    """这个攻打 QQ 上，按人去掉的时间。uid → 清空时间。"""
    acct = str(acct or "").strip()
    if not acct.isdigit():
        return {}
    prefix = f"failone:{acct}:"
    own = conn is None
    if own:
        conn = connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT name, IFNULL(value,'') FROM atk_signal WHERE name LIKE ?",
            (prefix + "%",)).fetchall()
    finally:
        if own:
            conn.close()
    out = {}
    width = len(prefix)
    for name, value in rows:
        uid = str(name or "")[width:]
        if uid:
            out[uid] = str(value or "")
    return out


def _op_live_uid(op, uid_cuts: dict) -> bool:
    """这个人被单独去掉之后，更早的失败不再写回。"""
    if not uid_cuts or not op or op[0] != "record":
        return True
    uid = str(op[2] if len(op) > 2 else "").strip()
    cut = uid_cuts.get(uid) or ""
    if not cut:
        return True
    ts = _op_ts(op)
    if not ts:
        return False
    return ts > cut


def _op_kept(op, cut: str, uid_cuts: dict) -> bool:
    return _op_live(op, cut) and _op_live_uid(op, uid_cuts)


def failed_uids() -> set:
    return set(failed_names())


def failed_names_in(city_id=None) -> list:
    """当前攻打号战败表里的名字。按 UID 认人，不看城市。

    city_id 不再参与判断。含还没落盘的队列。没有名字时用 uid。
    """
    del city_id
    acct = _fail_acct()

    def _read():
        conn = connect(timeout=DB_OP_TIMEOUT)
        try:
            rows = conn.execute(
                "SELECT uid, IFNULL(name,'') FROM atk_fail "
                "WHERE acct=? AND IFNULL(ret,0) NOT IN (21)",
                (acct,)).fetchall()
            return [(str(u).strip(), str(n or "").strip()) for u, n in rows if u]
        finally:
            conn.close()

    rows = _run_timeout(_read, default=[])
    names = {}
    if isinstance(rows, list):
        for uid, name in rows:
            if uid:
                names[uid] = name
    cut, uid_cuts = _fail_cut(acct), _fail_uid_cuts(acct)
    for op in _atk_q:
        if not _fail_op_mine(op) or not _op_kept(op, cut, uid_cuts):
            continue
        if op[0] == "wipe":
            names.clear()
        elif op[0] == "clear":
            names.pop(str(op[2]).strip(), None)
        elif op[0] == "record":
            uid = str(op[2]).strip()
            if not uid:
                continue
            if op[5] in (21,):
                names.pop(uid, None)
                continue
            names[uid] = str(op[3] or "").strip()
    out = []
    for uid, name in names.items():
        text = name or uid
        if text and text not in out:
            out.append(text)
    return out


def failed_names() -> dict:
    """当前攻打号战败表里的 uid → 当时记下的名字。ret=21 不算打不过。含还没落盘的队列。"""
    acct = _fail_acct()

    def _read():
        conn = connect(timeout=DB_OP_TIMEOUT)
        try:
            rows = conn.execute(
                "SELECT uid, IFNULL(name,'') FROM atk_fail "
                "WHERE acct=? AND IFNULL(ret,0) NOT IN (21)",
                (acct,)).fetchall()
            return {str(u).strip(): str(n or "").strip() for u, n in rows if u}
        finally:
            conn.close()
    got = _run_timeout(_read, default={})
    names = dict(got) if isinstance(got, dict) else {}
    cut, uid_cuts = _fail_cut(acct), _fail_uid_cuts(acct)
    for op in _atk_q:
        if not _fail_op_mine(op) or not _op_kept(op, cut, uid_cuts):
            continue
        if op[0] == "wipe":
            names.clear()
        elif op[0] == "clear":
            names.pop(str(op[2]).strip(), None)
        elif op[0] == "record":
            names[str(op[2]).strip()] = str(op[3] or "").strip()
    return names


def ignore_fail_once(uid) -> None:
    """这一次攻打断开战败库拦截。打完要清掉。"""
    _attack_local.ignore_fail = str(uid or "").strip()


def clear_ignore_fail() -> None:
    _attack_local.ignore_fail = ""


def same_failed(uid, live_name, names=None) -> bool:
    """这个现场的人是不是战败表里的那一个。

    uid 对上但名字对不上，多半是编号截断撞了别人，不能当成挡路。
    """
    uid = str(uid or "").strip()
    if not uid:
        return False
    if uid == str(getattr(_attack_local, "ignore_fail", "") or "").strip():
        return False
    if names is None:
        names = failed_names()
    if uid not in names:
        return False
    recorded = str(names.get(uid) or "").strip()
    live = str(live_name or "").strip()
    if live and recorded != live:
        return False
    return True


def uid_failed_for(user_id: int, uid: str) -> bool:
    """这个登录账号的攻打号，是不是已经打不过这个 UID。"""
    uid = str(uid or "").strip()
    qq = attack_qq_of(int(user_id or 0))
    if not uid or not qq:
        return False
    if _fail_acct() == qq:
        return in_atk_fail(uid)

    def _read():
        conn = connect(readonly=True, timeout=DB_OP_TIMEOUT)
        try:
            row = conn.execute(
                "SELECT 1 FROM atk_fail WHERE acct=? AND uid=? AND IFNULL(ret,0) NOT IN (21)",
                (qq, uid)).fetchone()
            return bool(row)
        finally:
            conn.close()

    return bool(_run_timeout(_read, default=False))


def in_atk_fail(uid) -> bool:
    """这个人现在算不算当前攻打号失败库里的。先看本轮还没落盘的队列，再查库。"""
    uid = str(uid or "").strip()
    if not uid:
        return False
    acct = _fail_acct()
    pending = None
    cut, uid_cuts = _fail_cut(acct), _fail_uid_cuts(acct)
    for op in _atk_q:
        if not _fail_op_mine(op) or not _op_kept(op, cut, uid_cuts):
            continue
        if op[0] == "wipe":
            pending = False
        elif op[0] == "clear" and op[2] == uid:
            pending = False
        elif op[0] == "record" and op[2] == uid:
            pending = True
    if pending is True:
        return True
    if pending is False:
        return False

    def _read():
        conn = connect(readonly=True, timeout=DB_OP_TIMEOUT)
        try:
            row = conn.execute(
                "SELECT 1 FROM atk_fail WHERE acct=? AND uid=? AND IFNULL(ret,0) NOT IN (21)",
                (acct, uid)).fetchone()
            return bool(row)
        finally:
            conn.close()

    return bool(_run_timeout(_read, default=False))


# 打人热路径不能同步写库：L 盘/DB Browser 一锁，sqlite3.connect 能卡住几分钟，
# 心跳发不出去，服务端直接掐连接。先记队列，断开前再 flush。
_atk_q = []


def record_atk_fail(uid, city_id=0, ret=None, reason="", name=""):
    uid = str(uid or "").strip()
    if uid:
        _atk_q.append(("record", _fail_acct(), uid, name or "", int(city_id or 0),
                       ret, reason or "", now_ts()))


def clear_atk_fail(uid=None):
    acct = _fail_acct()
    if uid is None:
        _atk_q.append(("wipe", acct, now_ts()))
        return
    uid = str(uid or "").strip()
    if uid:
        _atk_q.append(("clear", acct, uid, now_ts()))


def atk_fail_count(user_id: int) -> tuple:
    """这个登录账号的攻打 QQ 上，现在算打不过的有几人。返回 (人数, 攻打 QQ)。"""
    acct = attack_qq_of(int(user_id or 0))
    if not acct:
        return 0, ""
    conn = connect(readonly=True)
    try:
        row = conn.execute(
            "SELECT COUNT(*) FROM atk_fail WHERE acct=? AND IFNULL(ret,0) NOT IN (21)",
            (acct,)).fetchone()
    finally:
        conn.close()
    return (int(row[0] or 0) if row else 0), acct


def reset_atk_fail(user_id: int) -> tuple:
    """清空这个登录账号攻打 QQ 的战败库。返回 (清掉的人数, 错误)。

    网页和攻打进程不是同一个进程。库立刻删。攻打进程内存里还没落盘、
    时间早于这一下的记录丢掉，避免断开时又写回来。这一下之后新打不过的人仍会记下。
    同一个攻打 QQ 绑了几个登录账号，清的是同一份。
    """
    user_id = int(user_id or 0)
    acct = attack_qq_of(user_id)
    if not acct:
        return 0, "还没有攻打 QQ，没有战败库"
    stamp = now_ts()
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT COUNT(*) FROM atk_fail WHERE acct=? AND IFNULL(ret,0) NOT IN (21)",
            (acct,)).fetchone()
        removed = int(row[0] or 0) if row else 0
        conn.execute("DELETE FROM atk_fail WHERE acct=?", (acct,))
        conn.execute(
            "INSERT INTO atk_signal(name, value, at) VALUES (?,?,?) "
            "ON CONFLICT(name) DO UPDATE SET value=excluded.value, at=excluded.at",
            (f"failwipe:{acct}", stamp, stamp))
        conn.commit()
    finally:
        conn.close()
    log.info("登录账号 %s 清空攻打 QQ %s 的战败库，%d 人",
             username_of(user_id), acct, removed)
    return removed, ""


def list_atk_fails(user_id: int) -> tuple:
    """这个登录账号的攻打 QQ 上，算打不过的人。按 UID 认人。返回 (列表, 攻打 QQ)。"""
    acct = attack_qq_of(int(user_id or 0))
    if not acct:
        return [], ""
    conn = connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT uid, IFNULL(name,''), IFNULL(at,'') FROM atk_fail "
            "WHERE acct=? AND IFNULL(ret,0) NOT IN (21) "
            "ORDER BY at DESC, uid",
            (acct,)).fetchall()
    finally:
        conn.close()
    items = []
    for uid, name, at in rows:
        items.append({
            "uid": str(uid or ""),
            "name": str(name or ""),
            "at": beijing_ts(at) if at else "",
        })
    return items, acct


def reset_atk_fail_uid(user_id: int, uid: str) -> tuple:
    """从战败库去掉一个人。返回 (本来有没有, 名字, 错误)。

    库立刻删。攻打进程里还没落盘、早于这一下的同一人不再写回。
    之后再打不过，仍会重新记下。同一个攻打 QQ 上的账号共用这一份。
    """
    user_id = int(user_id or 0)
    uid = str(uid or "").strip()
    if not uid.isdigit() or len(uid) > 32:
        return False, "", "UID 要是数字"
    acct = attack_qq_of(user_id)
    if not acct:
        return False, "", "还没有攻打 QQ，没有战败库"
    stamp = now_ts()
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT IFNULL(name,'') FROM atk_fail WHERE acct=? AND uid=? "
            "AND IFNULL(ret,0) NOT IN (21)",
            (acct, uid)).fetchone()
        name = str(row[0] or "").strip() if row else ""
        had = row is not None
        conn.execute("DELETE FROM atk_fail WHERE acct=? AND uid=?", (acct, uid))
        conn.execute(
            "INSERT INTO atk_signal(name, value, at) VALUES (?,?,?) "
            "ON CONFLICT(name) DO UPDATE SET value=excluded.value, at=excluded.at",
            (f"failone:{acct}:{uid}", stamp, stamp))
        conn.commit()
    finally:
        conn.close()
    who = name or uid
    log.info("登录账号 %s 从攻打 QQ %s 的战败库去掉 %s",
             username_of(user_id), acct, who)
    return had, name, ""


_HIT_KEEP = 50
_hit_lock = threading.Lock()
_hits = {}
_user_team = {}
_hit_seq = 0
_HIT_TEXT = {
    "win": "打过", "lose": "打不过", "repel": "击退", "down": "被打",
    "sweep": "扫荡", "atk": "攻击",
}


def _team_of(user_id: int) -> int:
    """这个号当前已加入的编队。没加入是 0。结果记在内存里，队员变动时清掉。"""
    user_id = int(user_id or 0)
    if user_id <= 0:
        return 0
    with _hit_lock:
        if user_id in _user_team:
            return int(_user_team[user_id] or 0)

    def _read():
        conn = connect(readonly=True, timeout=DB_OP_TIMEOUT)
        try:
            row = conn.execute(
                "SELECT team_id FROM war_member WHERE user_id=? "
                "AND IFNULL(status,'wait')='in' ORDER BY team_id DESC LIMIT 1",
                (user_id,)).fetchone()
            return int(row[0]) if row else 0
        finally:
            conn.close()

    team_id = _run_timeout(_read, default=0) or 0
    with _hit_lock:
        _user_team[user_id] = int(team_id)
    return int(team_id)


def clear_team_hits(team_id) -> None:
    """这一支编队的现场战报丢掉。队员变动或重新攻打时用。"""
    try:
        team_id = int(team_id or 0)
    except (TypeError, ValueError):
        return
    if team_id <= 0:
        return
    with _hit_lock:
        _hits.pop(team_id, None)
        for uid, tid in list(_user_team.items()):
            if int(tid or 0) == team_id:
                _user_team.pop(uid, None)


def note_desk_hit(result, enemy_uid="", enemy_name="", city_id=0, detail="", pressing=False, hurt=None, loss=None) -> None:
    """编队攻打记一条现场战报。只放内存，不写库。"""
    global _hit_seq
    user_id = int(attack_context_user() or 0)
    result = str(result or "")
    if user_id <= 0 or result not in _HIT_TEXT:
        return
    team_id = _team_of(user_id)
    if not team_id:
        return
    enemy_uid = str(enemy_uid or "").strip()[:40]
    enemy_name = " ".join(str(enemy_name or "").split())[:40]
    detail = " ".join(str(detail or "").split())[:160]
    if not enemy_uid and not enemy_name and not detail:
        return
    try:
        city_id = int(city_id or 0)
    except (TypeError, ValueError):
        city_id = 0
    with _hit_lock:
        rows = _hits.setdefault(team_id, [])
        prev = rows[0] if rows else None
        dealt = hurt if isinstance(hurt, int) and not isinstance(hurt, bool) else None
        ours = loss if isinstance(loss, int) and not isinstance(loss, bool) else None
        if (result not in ("sweep", "atk") and prev and prev["user_id"] == user_id
                and prev["result"] == result and prev["enemy_uid"] == enemy_uid
                and prev["enemy_name"] == enemy_name):
            return
        _hit_seq += 1
        rows.insert(0, {
            "id": _hit_seq,
            "user_id": user_id,
            "enemy_uid": enemy_uid,
            "enemy_name": enemy_name,
            "city_id": city_id,
            "result": result,
            "detail": detail,
            "hurt": dealt,
            "loss": ours,
            "pressing": bool(pressing),
            "at": now_ts(),
        })
        del rows[_HIT_KEEP:]


def team_threats() -> dict:
    """正在打我方队员、而且这个号还没打不过的人。uids 和 names 都可能是空的。"""
    user_id = int(attack_context_user() or 0)
    empty = {"uids": set(), "names": set()}
    if user_id <= 0:
        return empty
    team_id = _team_of(user_id)
    if not team_id:
        return empty
    failed = failed_names()
    failed_nameset = {str(v).strip() for v in failed.values() if str(v).strip()}
    with _hit_lock:
        rows = list(_hits.get(team_id) or [])
    uids, names = set(), set()
    for row in rows:
        if not row.get("pressing") or int(row.get("user_id") or 0) == user_id:
            continue
        uid = str(row.get("enemy_uid") or "").strip()
        name = str(row.get("enemy_name") or "").strip()
        if uid and uid not in failed:
            uids.add(uid)
        elif name and name not in failed_nameset:
            names.add(name)
    return {"uids": uids, "names": names}


def list_desk_hits(team_id, page=1, who="", result="", q="") -> dict:
    """一支编队内存里最近 50 条攻打状态。按队员、结果和关键字筛过再分页。"""
    try:
        team_id = int(team_id or 0)
        page = int(page or 1)
    except (TypeError, ValueError):
        return {"items": [], "total": 0, "page": 1, "pages": 1}
    if team_id <= 0:
        return {"items": [], "total": 0, "page": 1, "pages": 1}
    who = str(who or "").strip().lower()
    result = str(result or "").strip()
    q = str(q or "").strip().lower()
    size = 10
    with _hit_lock:
        rows = [dict(row) for row in (_hits.get(team_id) or [])]
    conn = connect(readonly=True)
    try:
        ids = sorted({int(row["user_id"]) for row in rows})
        names = {}
        if ids:
            marks = ",".join("?" * len(ids))
            found = conn.execute(
                f"SELECT id, IFNULL(username,'') FROM app_user WHERE id IN ({marks})",
                ids).fetchall()
            names = {int(row[0]): row[1] for row in found}
        items = []
        for row in rows:
            city = int(row["city_id"] or 0)
            item = {
                "id": int(row["id"]),
                "user_id": int(row["user_id"]),
                "username": names.get(int(row["user_id"]), ""),
                "enemy_uid": row["enemy_uid"],
                "enemy_name": row["enemy_name"],
                "city_id": city,
                "city_name": city_name(city, conn) if city else "",
                "result": row["result"],
                "result_text": _HIT_TEXT.get(row["result"]) or row["result"],
                "detail": row["detail"],
                "hurt": row["hurt"] if isinstance(row.get("hurt"), int) and not isinstance(row.get("hurt"), bool) else None,
                "loss": row["loss"] if isinstance(row.get("loss"), int) and not isinstance(row.get("loss"), bool) else None,
                "pressing": bool(row["pressing"]),
                "at": beijing_ts(row["at"]),
            }
            if who and who not in item["username"].lower():
                continue
            if result and item["result"] != result:
                continue
            if q:
                blob = " ".join((
                    item["enemy_name"], item["enemy_uid"], item["city_name"],
                    str(item["city_id"] or ""), item["detail"], item["username"],
                )).lower()
                if q not in blob:
                    continue
            items.append(item)
    finally:
        conn.close()
    total = len(items)
    pages = max(1, (total + size - 1) // size)
    page = min(max(1, page), pages)
    start = (page - 1) * size
    return {"items": items[start:start + size], "total": total, "page": page, "pages": pages}


def flush_atk_fail():
    """战斗结束再写盘。打人线程最多等 DB_OP_TIMEOUT，写入仍会做完再关库。只动记下时那个攻打号的记录。"""
    global _atk_q
    if not _atk_q:
        return
    batch, _atk_q = _atk_q, []

    def _write():
        conn = connect(timeout=DB_OP_TIMEOUT)
        try:
            conn.execute("BEGIN IMMEDIATE")
            cuts = {}
            ones = {}
            for op in batch:
                acct = str(op[1] if len(op) > 1 else "")
                if acct not in cuts:
                    cuts[acct] = _fail_cut(acct, conn)
                    ones[acct] = _fail_uid_cuts(acct, conn)
                if not _op_kept(op, cuts[acct], ones.get(acct) or {}):
                    continue
                if op[0] == "wipe":
                    conn.execute("DELETE FROM atk_fail WHERE acct=?", (op[1],))
                elif op[0] == "clear":
                    conn.execute(
                        "DELETE FROM atk_fail WHERE acct=? AND uid=?",
                        (op[1], op[2]))
                elif op[0] == "record":
                    acct, uid, name, city_id, ret, reason = (
                        op[1], op[2], op[3], op[4], op[5], op[6])
                    conn.execute(
                        "INSERT INTO atk_fail(acct, uid, name, city_id, ret, reason, at) "
                        "VALUES (?,?,?,?,?,?,?) "
                        "ON CONFLICT(acct, uid) DO UPDATE SET "
                        "name=excluded.name, city_id=excluded.city_id, "
                        "ret=excluded.ret, reason=excluded.reason, at=excluded.at",
                        (acct, uid, name, city_id, ret, reason, now_ts()))
            conn.commit()
        finally:
            conn.close()

    _run_timeout(_write)


def find_player(uid: str):
    """按 baseid/uid 取最近一条驻地记录。没有返回 None。"""
    uid = str(uid or "").strip()
    if not uid:
        return None

    def _read():
        conn = connect(readonly=True, timeout=DB_OP_TIMEOUT)
        try:
            row = conn.execute(
                "SELECT p.uid, p.city_id, p.name, p.lvl, p.country_id, p.morale, "
                "IFNULL(o.occupy_country, c.country_id), c.name, IFNULL(p.page,0) "
                "FROM player p LEFT JOIN city c ON c.id=p.city_id "
                "LEFT JOIN city_occupy o ON o.city_id=p.city_id "
                "WHERE p.uid=? ORDER BY p.fetched_at DESC LIMIT 1",
                (uid,)).fetchone()
            if not row:
                return None
            return {"uid": row[0], "city_id": row[1], "name": row[2], "lvl": row[3],
                    "country_id": row[4], "morale": row[5],
                    "city_country": row[6], "city_name": row[7], "page": row[8]}
        finally:
            conn.close()

    got = _run_timeout(_read)
    return got if isinstance(got, dict) else None
