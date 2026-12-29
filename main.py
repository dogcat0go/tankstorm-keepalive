# tankstorm-keepalive  Copyright (C) 2026 Dimlitter
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# 本程序是自由软件：你可以依据自由软件基金会发布的 GNU Affero 通用公共许可证
# （第 3 版，或你选择的任何更新版本）之条款，再分发和/或修改它。
# 本程序希望能有用，但不提供任何担保；甚至不含适销性或特定用途适用性的默示担保。
# 详见随附的 LICENSE 文件，或 <https://www.gnu.org/licenses/>。
"""坦克风暴（QQ空间 appid 100616028）—— 命令行入口。

这个脚本干**两件互相独立**的事，别把它们混在一起：

  保活   `--keepalive`   常驻，连着游戏 socket 定时发心跳，防止被踢下线。
                         唯一职责就是别掉线，跑几天几周不停。
  每日   `--daily`       跑一轮每日任务然后退出。一次性批处理。

分开的理由：保活断线会自动重连，如果每日任务挂在里面，每次重连都要重跑一轮；
而且任务出错会牵连保活这个更重要的进程。要"连上顺带领一轮"就显式写
`--keepalive --daily`。

常用：
  python main.py --login       扫码登录（cookie 存 cookies.json，之后自动续期）
  python main.py --qq 攻打 --login     给「登录.账号」里的另一个号扫码
  python main.py --qq 攻打 --move 2302 用这个号寻径并打这座城
  python main.py --check       验证登录态，打印 uid/sid/level
  python main.py --keepalive   保活常驻
  python main.py --daily       跑一轮每日任务
  python main.py --list        列出每日任务及今日进度
  python main.py --reset       清空今日任务计数
  python main.py --country-war 10   单独跑国战：自动打摩多军团 10 次
  python main.py --city-players 2203              拉芝加哥玩家（从第 0 页）
  python main.py --city-players 2203 --city-page 232  从第 232 页继续
  python main.py --city-players 2203 --city-page 10 --city-page-end 20
  python main.py --watch-pages 1201:10-20 1301:0-8
  python main.py --watch-cities                    常驻：按 config 城市监视每 5 分钟刷新指定城
  python web.py                                    订阅页面，不连游戏，默认 0.0.0.0:8765
  python main.py --qq 972843421 --base-atk <UID>   进这个基地进攻，5 秒后撤回
  python main.py --atk 7826194927704102           离线打人（默认普通攻击 1 次）
  python main.py --atk 7826194927704102 --sweep --atk-times 2
  python main.py --atk-city 2302 --sweep          现场翻页打城：先打再看士气，击退/打不过换人
  python main.py --list-cities        列出全部城市 ID 与中文名
  python main.py --capture            扫码后打开钩子版游戏窗口，实时抓包。Ctrl+F8 给操作起名
  python main.py --pve                 征战世界，留空只打当前关
  python main.py --pve 20              从当前关打到第 20 关
  python main.py --pve 1-10,15         只打名单里的关（当前关必须在里面）
  python main.py --qq 攻打 --draw haoyin      英雄豪饮一次
  python main.py --qq 攻打 --draw admiral     高级将领单抽
  python main.py --qq 攻打 --draw admiral10   高级将领十连
  python main.py --pick general --count 99    招募自选包换 99 张高级将领卡
  python main.py --pick staff --count 1       招募自选包换 1 张高级参谋招募卡
  python main.py --pick lab --count 99        探索自选包换 99 张实验室探索卡
  python main.py --pick auto --count 99       探索自选包换 99 张军备自动化探索卡
  python main.py --lab50                      实验室探索 50 连，默认 1 次
  python main.py --egg                        把剩余彩蛋全部砸开
  python main.py --wish 5                     许愿树抽 5 次。不写次数就是 1 次
  python main.py --soul-token 1               买 1 个军魂领悟令。不写次数就是 1 个
  python main.py --train-book                 给正在训练的英雄用 1 本训练册
  python main.py --skill-book 4               按背包一半合成 4 级参谋技能书
  python main.py --stone 1                    买 1 个保护石。不写次数就是 1 次
  python main.py --gift                       打开背包里的献礼宝箱
  python main.py --drop-repair                摧毁背包里的建筑修复卡
  python main.py --soul 10                    将魂兑换 10 次，兑完就停
  python main.py --badge                      打开背包里的献礼徽章宝箱
  python main.py --donate                     捐献献礼徽章
  python main.py --tribute                    一键献礼：宝箱、修复卡、徽章宝箱、捐献、清理背包
  python main.py --strike                     精准打击打一下
  python main.py --guild-active               领取公会活跃里能领的档
  python main.py --drop 10001                 摧毁背包里的布防图
  python main.py --soul-reset 3               清空破阵的技能，消耗 1 个技能重置令
  python main.py --soul-roll 3 1              破阵第 1 格抽一次技能
"""

import argparse
import json
import os
import sys
import threading
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tankstorm import config_platform, engine, notify, paths, qzone, socket_keepalive  # noqa: E402
from tankstorm.log import get_logger                 # noqa: E402
from tankstorm.qq_login import QQSession, TICKET_OK, try_lock  # noqa: E402

log = get_logger()

# 打包成 exe 后，第一次运行把出厂配置复制到 exe 旁边，用户改那一份。
# 不复制的话用户看不到 config.json，也就无从配置。已存在则绝不覆盖。
for _f in ("config.json", "endpoints.json", "protocol.json"):
    if paths.ensure_user_copy(_f):
        log.info("已在程序目录生成 %s，可直接编辑", _f)

BASE_DIR = paths.app_dir()
# 配置和协议表：exe 旁边有就用用户那份，没有才用随包默认值
CONFIG_FILE = paths.data_file("config.json")
ENDPOINTS_FILE = paths.data_file("endpoints.json")
# 这两个一律写在程序目录：密钥文件和运行状态都是用户数据
LOCAL_CONFIG_FILE = paths.user_path("config.local.json")   # 放密钥，已 gitignore
STATE_FILE = paths.user_path("state.json")


def load_json(path: str, required: bool = True) -> dict:
    data, note = paths.load_json_dict(path)
    if data is None:
        if note:
            log.error("%s", note)
        if required:
            sys.exit(1)
        if note:
            log.error("这份本地配置先不用，服务照常启动")
        return {}
    if note:
        log.error("%s", note)
    return data


def _deep_merge(base: dict, over: dict) -> dict:
    """把 over 深度合并进 base（用于 config.local.json 覆盖 config.json 里的密钥）。"""
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep_merge(base[k], v)
        else:
            base[k] = v
    return base


def _cli_page_ranges(tokens, page, page_end):
    """命令行上的页范围。一座城可以有多段，返回 [(城市, 起始页, 结束页)]。"""
    from tankstorm import citydb

    bare = [t for t in tokens if ":" not in t]
    if bare and len(tokens) > 1:
        raise ValueError("多座城请每座都写成 城市:起始-结束，例如 1201:0-10;20-30 1301:0-8")
    raw = []
    if len(tokens) == 1 and bare:
        try:
            city = int(tokens[0])
        except ValueError:
            raise ValueError(f"无法识别 {tokens[0]}，写成 城市:起始-结束，例如 1201:0-10;20-30")
        if page_end is None:
            raise ValueError("单座城请带 --city-page-end，或写成 1201:0-10;20-30")
        raw.append((city, page, page_end))
    else:
        for token in tokens:
            city_s, sep, span = token.partition(":")
            bits = [p.strip() for p in span.replace("；", ";").split(";") if p.strip()]
            if not sep or not city_s or not bits:
                raise ValueError(f"无法识别 {token}，写成 1201:0-10;20-30")
            try:
                city = int(city_s)
            except ValueError:
                raise ValueError(f"无法识别 {token}，写成 1201:0-10;20-30")
            for bit in bits:
                start_s, dash, end_s = bit.partition("-")
                if not dash or start_s == "" or end_s == "":
                    raise ValueError(f"无法识别 {token}，写成 1201:0-10;20-30")
                try:
                    raw.append((city, int(start_s), int(end_s)))
                except ValueError:
                    raise ValueError(f"无法识别 {token}，写成 1201:0-10;20-30")
    order, grouped = [], {}
    for city, start, end in raw:
        if city <= 0:
            raise ValueError("城市 ID 要大于 0")
        if city not in grouped:
            order.append(city)
            grouped[city] = []
        grouped[city].append((start, end))
    spans = []
    for city in order:
        merged, why = citydb.parse_page_spans(citydb.format_page_spans(grouped[city]))
        if why:
            raise ValueError(f"城市 {city}：{why}")
        for start, end in merged:
            spans.append((city, start, end))
    return spans


def load_config() -> dict:
    config = load_json(CONFIG_FILE)
    local = load_json(LOCAL_CONFIG_FILE, required=False)  # 本地密钥文件，不进仓库
    return _deep_merge(config, local)


_QQ_LOCKS = {}
_QQ_LOCK_GUARD = threading.Lock()


def _lock_cookie(path: str, fatal: bool = True) -> bool:
    """同一份 cookie 只能有一个进程。不同攻打 QQ 各锁各的，可以同时开着。"""
    with _QQ_LOCK_GUARD:
        if path in _QQ_LOCKS:
            return True
        fh = open(path + ".lock", "a+")
        if not try_lock(fh):
            fh.close()
            if fatal:
                log.error("这个号已有进程在用 %s", path)
                sys.exit(1)
            log.info("这个号已有进程在用 %s", path)
            return False
        _QQ_LOCKS[path] = fh
        return True


def release_qq_lock(path: str = "") -> None:
    """放开这一份 cookie。不传路径就不动，避免把别的攻打 QQ 的锁放掉。"""
    path = str(path or "")
    if not path:
        return
    with _QQ_LOCK_GUARD:
        fh = _QQ_LOCKS.pop(path, None)
    if fh is not None:
        fh.close()


def _cookie_path(name: str, cookie: str) -> str:
    if not cookie or os.path.isabs(cookie) or ".." in cookie.split("/"):
        log.error("账号「%s」的 cookie 要写成程序目录下的相对路径", name)
        sys.exit(1)
    path = os.path.normpath(paths.user_path(cookie))
    root = os.path.normpath(paths.app_dir())
    if path != root and not path.startswith(root + os.sep):
        log.error("账号「%s」的 cookie 要写在程序目录里", name)
        sys.exit(1)
    return path


def _uin_in_cookie_file(path: str) -> str:
    if not os.path.exists(path):
        return ""
    try:
        with open(path, encoding="utf-8") as f:
            jar = json.load(f)
    except (OSError, ValueError):
        return ""
    picked = ""
    for c in jar:
        if not isinstance(c, dict) or c.get("name") != "uin":
            continue
        picked = str(c.get("value") or "").lstrip("o0")
        if "qq.com" in str(c.get("domain") or ""):
            return picked
    return picked


def open_qq(config: dict, name: str, fatal_lock: bool = True):
    """不带名字是扫描号：根目录 cookies.json，可以向「登录.内部QQ」要票据。
    带名字是攻打号：独立 cookie。只有该账号写了 NapCat.地址才向那一台要票，
    不发消息，也不借用扫描号的 NapCat。不能和扫描号是同一个 QQ。"""
    scan_path = os.path.normpath(paths.user_path("cookies.json"))
    if not name:
        if not _lock_cookie(scan_path, fatal=fatal_lock):
            return None
        qq = QQSession(scan_path)
        # 扫描号跟「登录.平台」走。cookie 里残留的空间 p_skey 不能把大厅入口盖掉。
        qq.set_platform(config_platform(config))
        return qq
    accounts = (config.get("登录") or {}).get("账号") or {}
    if not isinstance(accounts, dict):
        accounts = {}
    spec = accounts.get(name)
    uin = name[3:] if name.startswith("qq-") else name
    if not isinstance(spec, dict) and uin.isdigit() and 5 <= len(uin) <= 12:
        rel = f"accounts/qq-{uin}.json"
        if os.path.isfile(paths.user_path(rel)):
            name = f"qq-{uin}"
            spec = {"cookie": rel}
            accounts[name] = spec
    if not isinstance(spec, dict):
        names = [k for k, v in accounts.items() if isinstance(v, dict)]
        log.error("登录.账号 里没有「%s」%s", name,
                  ("。已有：" + "、".join(names)) if names else "")
        sys.exit(1)
    box = spec.get("NapCat") if isinstance(spec.get("NapCat"), dict) else {}
    napcat_api = str(box.get("地址") or "").strip().rstrip("/")
    napcat_token = str(box.get("Token") or "").strip()
    if spec.get("用NapCat") and not napcat_api:
        log.info("攻打号「%s」写了用NapCat，但没有 NapCat.地址，不向 NapCat 要票", name)
    account_uin = uin if uin.isdigit() and 5 <= len(uin) <= 12 else ""
    if not account_uin:
        cookie_name = str(spec.get("cookie") or "")
        mark = "qq-"
        base = cookie_name.rsplit("/", 1)[-1]
        if base.startswith(mark) and base.endswith(".json"):
            digits = base[len(mark):-5]
            if digits.isdigit() and 5 <= len(digits) <= 12:
                account_uin = digits
    by_name = {}
    for key, item in accounts.items():
        if not isinstance(item, dict):
            continue
        path = _cookie_path(key, str(item.get("cookie") or "").strip())
        if path == scan_path:
            log.error("攻打号「%s」不能使用扫描号的 cookies.json", key)
            sys.exit(1)
        other = next((n for n, p in by_name.items() if p == path), "")
        if other:
            log.error("攻打号「%s」和「%s」用了同一份 cookie", key, other)
            sys.exit(1)
        by_name[key] = path
    path = by_name[name]
    who = str(spec.get("扫码QQ") or "").strip()
    if who and (not who.isdigit() or not 5 <= len(who) <= 12):
        log.error("攻打号「%s」的扫码QQ 要写成 5 到 12 位数字", name)
        sys.exit(1)
    blocked = set()
    scan_uin = _uin_in_cookie_file(scan_path)
    if scan_uin:
        blocked.add(scan_uin)
    for key, item_path in by_name.items():
        if key == name:
            continue
        uin = _uin_in_cookie_file(item_path)
        if uin:
            blocked.add(uin)
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    qr = (path[:-5] if path.endswith(".json") else path) + ".qrcode.png"
    if not _lock_cookie(path, fatal=fatal_lock):
        return None
    qq = QQSession(path, qrcode_file=qr)
    qq.apply_config_platform(config)
    qq.napcat_api = napcat_api
    qq.napcat_token = napcat_token
    qq.use_napcat = bool(napcat_api)
    qq.bound_uin = account_uin
    qq.attack_account = True
    qq.account_name = name
    qq.notify_qq = who
    qq.blocked_uins = blocked
    if qq.shares_blocked_uin():
        sys.exit(1)
    config.setdefault("登录", {})["推送登录QQ号"] = ""
    log.info("使用攻打号「%s」，cookie=%s", name, path)
    return qq


def main() -> int:
    parser = argparse.ArgumentParser(
        description="坦克风暴：保活守护 + 每日任务 + 国战（三件独立的事）",
        epilog="本程序是自由软件，依 GNU AGPL-3.0 或更新版本授权，不提供任何担保。"
               "源码：https://github.com/Dimlitter/tankstorm-keepalive",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    g1 = parser.add_argument_group("登录")
    g1.add_argument("--qq", metavar="名字", default="",
                    help="攻打号。可写「登录.账号」里的名字，或 QQ 号"
                         "（用 accounts/qq-该号.json）。扫描不要加这个参数")
    g1.add_argument("--login", action="store_true", help="强制重新扫码登录")
    g1.add_argument("--check", action="store_true", help="验证登录态并打印上下文")
    g1.add_argument("--import-device", metavar="文件",
                    help="从浏览器搬一次设备记录以启用推送登录（一次性，"
                         "文件里放浏览器的 Cookie；给 - 表示从标准输入读）")
    g1.add_argument("--platform", default="", metavar="入口",
                    help="登录入口：空间 或 大厅。"
                         "--capture 不写时，开跑前会问一句")

    g2 = parser.add_argument_group("保活（常驻）")
    g2.add_argument("--keepalive", action="store_true",
                    help="连游戏 socket 定时心跳，防掉线；断线自动重连")

    g3 = parser.add_argument_group("每日任务（一次性）")
    g3.add_argument("--daily", action="store_true",
                    help="跑一轮每日任务后退出；与 --keepalive 同时给则由保活带着跑")
    g3.add_argument("--only", metavar="任务名", default="",
                    help="配合 --daily：这一轮只做这一项，其它开关这次不算")
    g3.add_argument("--list", action="store_true", help="列出每日任务及今日进度")
    g3.add_argument("--reset", action="store_true", help="清空今日任务计数")

    g5 = parser.add_argument_group("国战")
    g5.add_argument("--country-war", type=int, metavar="次数", default=0,
                    help="自动扫荡摩多军团 N 次（行动力够就扫荡，不够改普通攻击，"
                         "低于 5 点停手）")
    g5.add_argument("--city-players", type=int, metavar="城市ID", default=None,
                    help="查询指定城市内的全部玩家，写入 city_players.db")
    g5.add_argument("--city-country", type=int, metavar="国家ID", default=0,
                    help="配合 --city-players / --atk：城市所属国家；"
                         "拉玩家时不填则用自己的国家，打人时不填则查库")
    g5.add_argument("--city-page", type=int, metavar="页码", default=0,
                    help="从第几页开始（0 起算，含这一页。"
                         "上次停在第 231 页就传 232。"
                         "订阅页面上的页数要减 1）")
    g5.add_argument("--city-page-end", type=int, metavar="页码", default=None,
                    help="翻到第几页为止（0 起算，含这一页）。"
                         "配合 --city-players 只拉一轮；"
                         "配合 --watch-pages 每 5 分钟重复这段")
    g5.add_argument("--watch-pages", nargs="*", default=None,
                    metavar="城市:起始-结束",
                    help="常驻：每 5 分钟按各自的页范围翻这些城。"
                         "可写多座。一座城多段用分号：1201:0-10;20-30 1301:0-8。"
                         "页码从 0 起，含结束页。只写一座城 ID 时仍用 "
                         "--city-page 和 --city-page-end。"
                         "不带参数则用 config「页范围监视.范围」。"
                         "不删范围外的人。间隔见「间隔秒」")
    g5.add_argument("--base-atk", metavar="UID", default=None,
                    help="测试：进入这个玩家基地并发一次进攻，5 秒后撤回再回家。"
                         "照 2026-10-17 雷电24 的抓包。必须 --qq")
    g5.add_argument("--atk", metavar="BASEID", default=None,
                    help="离线打指定玩家（type:14 普通攻击；加 --sweep 改扫荡。"
                         "不迁城，目标须在邻城）")
    g5.add_argument("--atk-times", type=int, metavar="次数", default=1,
                    help="配合 --atk：打几次，默认 1。打城时无效（一人打到击退或打不过）")
    g5.add_argument("--sweep", action="store_true",
                    help="配合 --atk / --atk-city：用 type:19 扫荡（15 点行动力），"
                         "默认 type:14 普通攻击（5 点）")
    g5.add_argument("--atk-city", type=int, metavar="城市ID", default=None,
                    help="不带 --atk：现场翻页打这座城。每人先打、再看士气，"
                         "归零或不在城内才换下一个；第一次就被拒记失败。"
                         "行动力低于 15 自动开恢复卡。带 --atk：指定目标所在城市")
    g5.add_argument("--watch-cities", action="store_true",
                    help="常驻刷新 config「城市监视.城市」和网页订阅的城；"
                         "间隔见「间隔秒」，默认 5 分钟。走保活同一条连接")
    g5.add_argument("--web", action="store_true",
                    help="已分开。订阅页面请另开 python3 web.py，不再挂在这个进程里")
    g5.add_argument("--list-cities", action="store_true",
                    help="列出全部城市 ID 与中文名（读官方配置表，不用登录）")
    g5.add_argument("--move", type=int, metavar="城市ID", default=None,
                    help="沿路线走到能打到这座城的相邻城，然后扫荡这座城"
                         "（type:19，每次 15 点行动力）。敌城有人就先扫荡")
    g5.add_argument("--orders", action="store_true",
                    help="领取页面上中级、高级提交的远程扫码攻打。必须 --qq。"
                         "和扫描进程可以同时开")
    g5.add_argument("--route", type=int, metavar="城市ID", default=None,
                    help="规划怎么打到这座城。当前城市和自己的国家从国战面板读。"
                         "同国城市直接通过，异国城市须先占领。"
                         "只打印路线，不迁城、不发攻击")

    g6 = parser.add_argument_group("成就建筑拨款")
    g6.add_argument("--fund", type=int, metavar="建筑ID", default=None,
                    help="每次全部拨款前，打开背包里的资源包和各面额资源卡。"
                         "1000 万资源包先开成 1000 万金属卡和石油卡。"
                         "次数见 --fund-times")
    g6.add_argument("--fund-times", type=int, metavar="次数", default=1,
                    help="全部拨款的次数，默认 1。每一次都会先打开资源包和各面额资源卡")
    g6.add_argument("--parts-fund", action="store_true",
                    help="连上后重发 2026-11-14 抓到的配件成长基金第8挡领取，"
                         "看 ret 后退出。线上是 RceTaskOpt 04a7，"
                         "nMsgIndex=10、nFlag=3、nModule=18、档位 1000003")

    g7 = parser.add_argument_group("征战世界")
    g7.add_argument("--pve", nargs="?", const="", default=None, metavar="关卡",
                    help="打征战世界后退出。不带参数只打当前关。"
                         "只写一个数字就是终点关，从当前关打到这一关。"
                         "写成 1-10 或 3,5,8 时，当前关不在名单里会停，不会跳关")

    g4 = parser.add_argument_group("其它")
    g4.add_argument("--draw", choices=("haoyin", "admiral", "admiral10", "agent10"),
                    help="连上后只发这一种，打印回包后退出。"
                         "haoyin=英雄豪饮，耗 1 个物品 10061；"
                         "admiral=高级将领单抽，耗 1 个物品 10020；"
                         "admiral10=高级将领十连，耗 10 个物品 10020；"
                         "agent10=紫色特工令十连，耗 10 个物品 10095")
    g4.add_argument("--pick", choices=("general", "staff", "lab", "auto"),
                    help="用自选包换成指定卡后退出。"
                         "general=招募包换高级将领卡，staff=招募包换高级参谋招募卡，"
                         "lab=探索包换实验室探索卡，auto=探索包换军备自动化探索卡。"
                         "张数用 --count")
    g4.add_argument("--count", type=int, default=1, metavar="张数",
                    help="自选包要换出的张数，也是消耗的包数。默认 1")
    g4.add_argument("--lab50", nargs="?", const=1, type=int, default=None,
                    metavar="次数",
                    help="实验室探索 50 连后退出。一次用 50 张实验室探索卡，"
                         "credit 写 0。次数默认 1")
    g4.add_argument("--blast", nargs="?", const=1, type=int, default=None,
                    metavar="数量",
                    help="连上游戏造 N 个爆破兵（默认 1）。开工失败时把线上字段和生产槽打出来")
    g4.add_argument("--egg", action="store_true",
                    help="连上后把剩余彩蛋全部砸开再退出。"
                         "每砸一个消耗 1 个物品 10015")
    g4.add_argument("--train-book", nargs="?", const=1, type=int, default=None,
                    metavar="本数",
                    help="连上后给一个正在训练的英雄用 N 本训练册再退出，默认 1，最多 999。"
                         "协议物品号 1057，类型 78")
    g4.add_argument("--stone", nargs="?", const=1, type=int, default=None,
                    metavar="次数",
                    help="连上后购买 N 个保护石再退出，默认 1，最多 999。"
                         "商店 1112，单价 2，credittype=4")
    g4.add_argument("--skill-book", type=int, metavar="等级",
                    help="连上后合成这一级参谋技能书再退出。"
                         "等级 1 到 10。数量是背包里这一级的一半。"
                         "这次抓到的是 4 级（物品 10146）")
    g4.add_argument("--wish", nargs="?", const=1, type=int, default=None,
                    metavar="次数",
                    help="连上后许愿树抽 N 次再退出，默认 1。"
                         "先开一次面板，再按次数发 type=8、activetype=2")
    g4.add_argument("--soul-token", nargs="?", const=1, type=int, default=None,
                    metavar="个数",
                    help="连上后购买 N 个军魂领悟令再退出，默认 1。"
                         "先开面板 type=0、activetype=2，再买 type=10、index=2、num=1")
    g4.add_argument("--gift", action="store_true",
                    help="连上后把背包里的献礼宝箱 30156 全部打开再退出")
    g4.add_argument("--drop-repair", action="store_true",
                    help="连上后把背包里的建筑修复卡 10127 全部摧毁再退出。"
                         "不修复建筑")
    g4.add_argument("--soul", nargs="?", const=1, type=int, default=None,
                    metavar="次数",
                    help="连上后将魂兑换 N 次再退出，默认 1。"
                         "每次 type=-1、free=1、credit=900。没有回包或被拒就当兑完")
    g4.add_argument("--badge", action="store_true",
                    help="连上后把背包里的献礼徽章宝箱 30157 全部打开再退出")
    g4.add_argument("--donate", action="store_true",
                    help="连上后直接捐献献礼徽章再退出。"
                         "只发 type=2、activeType=1，不先开面板")
    g4.add_argument("--tribute", action="store_true",
                    help="一键献礼：打开献礼宝箱，摧毁建筑修复卡，"
                         "打开献礼徽章宝箱，捐献献礼徽章，再清理背包")
    g4.add_argument("--strike", action="store_true",
                    help="连上后打开精准打击并打一下再退出。"
                         "只发 type=1，不带奖励编号")
    g4.add_argument("--guild-active", action="store_true",
                    help="连上后打开公会活跃，把可领的档领完再退出。"
                         "type=350 开面板，type=351 从低档往高档领。不参加公会任务")
    g4.add_argument("--drop", type=int, metavar="物品",
                    help="连上后把背包里的这一种物品全部摧毁再退出。"
                         "optType=1，一次最多 99 张。布防图是 10001")
    g4.add_argument("--soul-reset", type=int, metavar="军魂",
                    help="连上后清空这一本军魂的技能再退出。"
                         "军魂 1 不屈、2 无畏、3 破阵。"
                         "只发 type=6，消耗 1 个技能重置令，按清掉的技能数退还军魂点")
    g4.add_argument("--soul-roll", nargs=2, type=int, metavar=("军魂", "槽位"),
                    help="连上后对这一本军魂的这一格抽一次技能再退出。"
                         "军魂 1 不屈、2 无畏、3 破阵，槽位 1 到 5。"
                         "只发 type=3，扣 100 军魂点，不发重置令")
    g4.add_argument("--capture", action="store_true",
                    help="扫码登录后打开钩子版 Flash 窗口，实时抓游戏明文包。"
                         "登录可选空间或大厅。游戏窗口仍是 flash_host，"
                         "不要开官方大厅客户端。请先停掉 --keepalive。"
                         "窗口里 Ctrl+F8 给刚做的操作起名，写进同一份日志")
    g4.add_argument("--task", help="（旧的 HTTP 接口任务，见 endpoints.json）")
    g4.add_argument("--real", action="store_true",
                    help="（已废弃，保留兼容：现在 --daily 一律真实发送）")
    args = parser.parse_args()

    # 什么都不给就打印用法。以前默认会去跑 endpoints.json 里那套早已废弃的
    # HTTP 任务，全部失败还把退出码带成 1，看着像登录坏了。
    if args.only and not args.daily:
        log.error("--only 要和 --daily 一起用")
        return 1

    if not any((args.login, args.check, args.keepalive, args.daily,
                args.list, args.reset, args.task, args.import_device,
                args.country_war, args.city_players is not None,
                args.atk, args.base_atk, args.atk_city is not None, args.watch_cities,
                args.watch_pages is not None,
                args.web, args.list_cities, args.route is not None,
                args.move is not None, args.orders,
                args.capture, args.fund is not None, args.parts_fund,
                args.pve is not None, args.draw, args.pick, args.lab50 is not None,
                args.blast is not None, args.egg, args.strike,
                args.guild_active, args.drop is not None,
                args.wish is not None, args.soul_token is not None, args.gift, args.drop_repair,
                args.train_book is not None, args.skill_book is not None,
                args.stone is not None,
                args.soul is not None, args.badge, args.donate, args.tribute,
                args.soul_roll, args.soul_reset is not None)):
        parser.print_help()
        return 0

    if args.web and not any((args.login, args.check, args.keepalive, args.daily,
                              args.list, args.reset, args.task, args.import_device,
                              args.country_war, args.city_players is not None,
                              args.atk, args.base_atk, args.atk_city is not None,
                              args.watch_cities,
                              args.watch_pages is not None, args.list_cities,
                              args.route is not None, args.move is not None,
                              args.orders,
                              args.capture, args.fund is not None, args.parts_fund,
                              args.pve is not None, args.draw, args.pick, args.lab50 is not None,
                              args.blast is not None, args.egg, args.strike,
                              args.guild_active, args.drop is not None,
                args.soul_roll, args.soul_reset is not None)):
        log.error("订阅页面已和游戏分开。另开一个进程：python3 web.py")
        return 1

    config = load_config()
    endpoints = load_json(ENDPOINTS_FILE)

    if args.list_cities:
        from tankstorm import citydb
        try:
            rows = citydb.list_cities()
        except Exception as exc:
            log.error("拉城市目录失败：%s", exc)
            return 1
        print(f"\n{'ID':<8} {'城市':<16} {'阵营ID':<8} 阵营")
        print("-" * 52)
        for cid, name, n_id, n_name in rows:
            print(f"{cid:<8} {name:<16} {str(n_id or ''):<8} {n_name}")
        print("-" * 52)
        print(f"共 {len(rows)} 座  库文件 {citydb.DB_FILE}\n")
        return 0

    if args.reset:
        from tankstorm import daily as _daily
        if os.path.exists(_daily.STATE_FILE):
            os.remove(_daily.STATE_FILE)
            print(f"已清空今日任务计数：{_daily.STATE_FILE}")
        else:
            print("今日计数本来就是空的")
        if not args.daily:
            return 0

    if args.list:
        from tankstorm import daily as _daily
        sw = (config.get("每日任务", {}) or {}).get("任务", {})
        conf = config.get("每日任务", {}) or {}
        st = _daily._load_state()
        print(f"\n每日任务（{'已启用' if conf.get('启用') else '未启用'}，"
              f"实发模式）")
        print(f"{'执行顺序':<4} {'任务':<12} {'opcode':<8} {'消息':<22} "
              f"{'上限':<5} {'今日':<5} {'参数':<6} 开关")
        print("-" * 92)
        i = 0
        for t in _daily.iter_run():
            if t is None:
                for key, _name in _daily.CAMPAIGN_EXTRAS:
                    i += 1
                    done = st.get("done", {}).get(key, 0)
                    on = "✅开" if sw.get(key) else "  关"
                    print(f"{i:>4}   {key:<12} {'045b':<8} {'RcePVEFightOpt':<22} "
                          f"{'1':<5} {done:<5} {'实测':<6} {on}")
                continue
            i += 1
            done = st.get("done", {}).get(t.key, 0)
            on = "✅开" if sw.get(t.key) else "  关"
            cd = f"/{t.cooldown_sec // 60}分冷却" if t.cooldown_sec else ""
            mark = "实测" if t.confidence == "实测" else "待确认"
            print(f"{i:>4}   {t.key:<12} {t.opcode:<8} {t.msg:<22} "
                  f"{str(t.max_per_day) + cd:<5} {done:<5} {mark:<6} {on}")
        print("-" * 92)
        print("『实测』= 参数来自真实抓包，可放心开；『待确认』= 默认跳过，需先抓包核对")
        print("周任务、每日任务领奖排在后面。第三次、第4次征战接着做，"
              "清理背包再做，将领授勋和加强授勋排在最后\n")
        return 0

    # 同日去重只对旧的 HTTP 任务有意义。每日任务自己按 logs/daily-state.json
    # 记每项的次数，比"今天整体跑没跑过"精确得多，不该再被这个开关拦住。
    if config.get("同日去重", False) and args.task:
        state = load_json(STATE_FILE, required=False)
        if state.get("last_run") == date.today().isoformat():
            log.info("今天已经跑过（state.json），退出。删掉 state.json 可强制重跑")
            return 0

    attacking = (args.move is not None or bool(args.atk) or bool(args.base_atk)
                 or args.atk_city is not None or args.orders)
    scanning = bool(args.keepalive or args.watch_cities
                    or args.watch_pages is not None)
    if attacking and not args.qq:
        log.error("攻打必须用 --qq 指定攻打号，不能用扫描号的 cookies.json")
        return 1
    if args.qq and scanning:
        log.error("「%s」是攻打号，不能用来扫描。扫描进程不要加 --qq", args.qq)
        return 1

    qq = open_qq(config, args.qq)
    if args.platform or args.capture:
        raw = (args.platform or "").strip()
        if not raw and args.capture and sys.stdin.isatty():
            default = qq.platform
            print(f"这次抓包从哪登录？空间 / 大厅（直接回车 = {default}）", flush=True)
            raw = input().strip() or default
        elif not raw:
            raw = qq.platform
        hall = {"大厅", "hall", "qqgame", "游戏大厅", "qq游戏大厅", "2"}
        space = {"空间", "qzone", "qq空间", "1"}
        key = raw.lower()
        if raw in hall or key in hall:
            plat = "大厅"
        elif raw in space or key in space:
            plat = "空间"
        else:
            log.error("登录入口只能是空间或大厅，收到：%s", raw)
            return 1
        qq.set_platform(plat)
        config.setdefault("登录", {})["平台"] = plat
        log.info("这次登录走%s", plat)

    # 一次性引导：把浏览器的设备记录搬进来，之后推送登录才有 dev_mid_sig 可用。
    # pt_fetch_dev_uin 只能给已有的续期，签发不出第一个，所以只能这么来。
    if args.import_device:
        if args.import_device == "-":
            text = sys.stdin.read()
        else:
            with open(args.import_device, encoding="utf-8") as f:
                text = f.read()
        try:
            got = qq.import_device_cookies(text)
        except (ValueError, KeyError, TypeError) as exc:
            log.error("设备记录解析失败：%s", exc)
            return 1
        if not got:
            log.error("没找到可用的设备记录。至少要有 dev_mid_sig —— "
                      "在浏览器里打开 ptlogin2.qq.com 的页面，从开发者工具里"
                      "把 Cookie 复制出来")
            return 1
        log.info("已导入 %s", "、".join(got))
        log.info("设备状态：%s", qq.device_status())
        return 0

    if args.only:
        from tankstorm.daily import switch_keys
        name = args.only.strip()
        known = switch_keys()
        if name not in known:
            log.error("没有这项每日任务：%s", name)
            return 1
        block = config.setdefault("每日任务", {}).setdefault("任务", {})
        for key in known:
            block[key] = key == name
        # 只测这一项时不看今天已经做过。正式每日任务仍然按当天次数停。
        config.setdefault("每日任务", {})["忽略今日次数"] = True
        log.info("这一轮只做：%s", name)

    # 保活：常驻。--keepalive --daily 时才顺带跑一轮任务
    if args.city_page < 0 or (args.city_page_end is not None and args.city_page_end < 0):
        log.error("页码从 0 起，不能是负数")
        return 1
    if args.city_page_end is not None and args.city_page_end < args.city_page:
        log.error("结束页 %s 小于起始页 %s", args.city_page_end, args.city_page)
        return 1
    if args.watch_pages is not None:
        span = config.setdefault("页范围监视", {})
        if args.watch_pages:
            try:
                specs = _cli_page_ranges(args.watch_pages, args.city_page,
                                         args.city_page_end)
            except ValueError as exc:
                log.error("%s", exc)
                return 1
            span["范围"] = [{"城市": c, "起始页": a, "结束页": b}
                          for c, a, b in specs]
        span["启用"] = True
        from tankstorm.socket_keepalive import _page_range_jobs
        from tankstorm import citydb
        saved_plan = None
        try:
            saved_plan = citydb.get_scan_plan()
        except Exception as exc:
            log.info("读扫描安排失败：%s", exc)
        if not _page_range_jobs(config)[0] and not (saved_plan and saved_plan.get("jobs")):
            log.error("页范围监视没有可用的城市。写成 1201:0-10;20-30 1301:0-8，"
                      "或在管理页的扫描号里加上，或填 config「页范围监视.范围」")
            return 1
        config.setdefault("保持活跃", {})["启用"] = True
    if args.watch_cities:
        w = config.setdefault("城市监视", {})
        w["启用"] = True
        from tankstorm import citydb
        ids = w.get("城市") or []
        subs = citydb.watch_city_ids()
        if not ids and not subs:
            log.error("config「城市监视.城市」是空的，网页里也还没有订阅。"
                      "先 python3 web.py 加上，或在 config 里填城市 ID")
            return 1
        config.setdefault("保持活跃", {})["启用"] = True
    if args.web:
        log.error("订阅页面已和游戏分开，这个进程不再监听网页。另开：python3 web.py")
    if args.keepalive or args.watch_cities or args.watch_pages is not None:
        return socket_keepalive.run(qq, config, with_daily=args.daily)

    if args.capture:
        from tankstorm import live_capture
        return live_capture.run(qq, config)

    # 国战自动战斗：连一次、打 N 次、退出
    if args.country_war:
        return socket_keepalive.run_country_war_once(qq, config,
                                                     args.country_war)

    # 城市玩家：连一次、开指定城市面板、把列表打出来、退出
    if args.route is not None:
        return socket_keepalive.run_route_once(
            qq, config, args.route, args.city_country)

    if args.orders:
        return socket_keepalive.run_remote_orders(qq, config)

    if args.move is not None:
        return socket_keepalive.run_move_once(
            qq, config, args.move, sweep=args.sweep, country=args.city_country)

    if args.city_players is not None:
        return socket_keepalive.run_city_players_once(
            qq, config, args.city_players, args.city_country, args.city_page,
            end_page=args.city_page_end)

    if args.base_atk:
        return socket_keepalive.run_base_atk_once(qq, config, args.base_atk)

    # 离线打人：连一次、开目标城面板、type:14/19，不迁城
    if args.atk:
        return socket_keepalive.run_attack_once(
            qq, config, args.atk, times=args.atk_times, sweep=args.sweep,
            city_id=args.atk_city or 0, country=args.city_country)

    if args.atk_city is not None:
        return socket_keepalive.run_farm_city_once(
            qq, config, args.atk_city, times=args.atk_times, sweep=args.sweep,
            country=args.city_country)

    if args.fund is not None:
        return socket_keepalive.run_fund_once(
            qq, config, args.fund, args.fund_times)

    if args.parts_fund:
        return socket_keepalive.run_parts_fund_once(qq, config)

    if args.pve is not None:
        return socket_keepalive.run_pve_once(qq, config, args.pve)

    if args.pick and args.lab50 is not None:
        log.error("--pick 和 --lab50 分开跑")
        return 1

    if args.pick:
        return socket_keepalive.run_pick_once(qq, config, args.pick, args.count)

    if args.lab50 is not None:
        return socket_keepalive.run_lab50_once(qq, config, args.lab50)

    if args.blast is not None:
        if args.blast < 1:
            log.error("--blast 数量至少是 1")
            return 1
        return socket_keepalive.run_blast_once(qq, config, args.blast)

    if args.egg:
        return socket_keepalive.run_egg_once(qq, config)

    if args.train_book is not None:
        if not 1 <= args.train_book <= 999:
            log.error("训练册本数要在 1 到 999")
            return 1
        return socket_keepalive.run_train_book_once(qq, config, args.train_book)

    if args.stone is not None:
        if not 1 <= args.stone <= 999:
            log.error("保护石次数要在 1 到 999")
            return 1
        return socket_keepalive.run_stone_once(qq, config, args.stone)

    if args.skill_book is not None:
        if not 1 <= args.skill_book <= 10:
            log.error("参谋技能书等级要在 1 到 10")
            return 1
        return socket_keepalive.run_skill_book_once(qq, config, args.skill_book)

    if args.wish is not None:
        if args.wish < 1:
            log.error("许愿次数至少是 1")
            return 1
        return socket_keepalive.run_wish_once(qq, config, args.wish)

    if args.soul_token is not None:
        if not 1 <= args.soul_token <= 999:
            log.error("军魂领悟令个数要在 1 到 999")
            return 1
        return socket_keepalive.run_soul_token_once(qq, config, args.soul_token)

    if args.gift:
        return socket_keepalive.run_gift_once(qq, config)

    if args.drop_repair:
        return socket_keepalive.run_drop_repair_once(qq, config)

    if args.soul is not None:
        if args.soul < 1:
            log.error("将魂兑换次数至少是 1")
            return 1
        return socket_keepalive.run_soul_once(qq, config, args.soul)

    if args.badge:
        return socket_keepalive.run_badge_once(qq, config)

    if args.donate:
        return socket_keepalive.run_donate_once(qq, config)

    if args.tribute:
        return socket_keepalive.run_tribute_once(qq, config)

    if args.strike:
        return socket_keepalive.run_strike_once(qq, config)

    if args.guild_active:
        return socket_keepalive.run_guild_active_once(qq, config)

    if args.drop is not None:
        if args.drop <= 0:
            log.error("物品编号不对")
            return 1
        return socket_keepalive.run_drop_once(qq, config, args.drop)

    if args.soul_reset is not None:
        return socket_keepalive.run_soul_reset_once(qq, config, args.soul_reset)

    if args.soul_roll:
        return socket_keepalive.run_soul_roll_once(
            qq, config, args.soul_roll[0], args.soul_roll[1])

    if args.draw:
        return socket_keepalive.run_draw_once(qq, config, args.draw)

    # 每日任务：连一次、跑一轮、退出
    if args.daily:
        config.setdefault("每日任务", {})["启用"] = True
        return socket_keepalive.run_daily_once(qq, config)

    # 需要人工介入时把二维码推到 PushPlus。配了 QQ 号则走「推送登录」，
    # 手机QQ点确认即可，不用扫码（存图后同机扫码会被腾讯拒）。
    push_uin = (config.get("登录", {}) or {}).get("推送登录QQ号") or qq.uin or None

    def on_qr(path, pushed=False):
        notify.send_admin_login_qr(config, path)
        if pushed:
            notify.send_qrcode(config, "坦克风暴：请在手机QQ点「确认登录」", path,
                               note=f"已向 QQ {push_uin} 推送登录确认，"
                                    f"<b>打开手机QQ点确认即可，不用扫码</b>。")
        else:
            notify.send_qrcode(config, "坦克风暴：请扫码登录", path,
                               note="请用<b>另一台设备</b>打开本条消息再扫码。")

    if not args.login and qq.is_valid() != TICKET_OK:
        qq.adopt_napcat(config)
    if args.login and qq.attack_account:
        if not socket_keepalive.relogin_with_push(qq, config):
            return 1
    elif args.login:
        if not qq.qr_login(on_qr=on_qr, push_uin=push_uin):
            return 1
    elif not qq.ensure_login(on_qr=on_qr, push_uin=push_uin):
        return 1
    if qq.shares_blocked_uin():
        return 1

    ctx = qzone.get_game_context(qq)
    if args.check:
        printable = {k: (v[:12] + "…" if isinstance(v, str) and len(v) > 16 else v)
                     for k, v in ctx.items() if k not in ("skey",)}
        log.info("提取到的上下文: %s", json.dumps(printable, ensure_ascii=False))
        log.info("设备状态：%s", qq.device_status())
        return 0

    if args.login:      # --login 到这里就算完了，别再去跑那套废弃的 HTTP 任务
        log.info("登录完成，uin=%s", qq.uin)
        return 0

    # 旧的 HTTP 接口任务（endpoints.json），只有显式 --task 才会走到
    results = engine.run_tasks(qq.session, endpoints, config, ctx, only=args.task)
    summary = engine.summarize(results)
    log.info("执行完毕:\n%s", summary)

    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump({"last_run": date.today().isoformat()}, f)

    failed = any(r.status == "失败" for r in results)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
