# tankstorm-keepalive  Copyright (C) 2026 Dimlitter
# SPDX-License-Identifier: AGPL-3.0-or-later
"""密码登录的短信验证。

2026-12-30 在 QQ 游戏大厅登录页抓到，记录在 feat/pwd-login 的提交 e954ec6：
滑块之后 login 回 ptuiCB 10009，第 3 段跳转地址是空的，第 5 段是掩码手机号。
随后打开 /web/verify/iframe，参数有 uin、pt_sms_phone、appid、pt_3rd_aid。
点发送验证码是 GET /ssl/send_sms_code，参数 bkn、uin、aid、pt_sms_ticket。
验证页脚本从 cookie 读取 pt_sms_ticket。成功回包是 10012。
提交验证码仍走 /ssl/login，多一个 pt_sms_code。错误是 10010，成功是 0，
再跳 check_sig。
"""

import re

SMS_NEED = "10009"
SMS_BAD = "10010"
SMS_SENT = "10012"
SMS_HTTP_TIMEOUT = 20
SEND_URL = "https://xui.ptlogin2.qq.com/ssl/send_sms_code"
LOGIN_URL = "https://xui.ptlogin2.qq.com/ssl/login"
LOGIN_REFERER = "https://xui.ptlogin2.qq.com/"


def parse_login_cb(text: str):
    """拆 ptuiCB。10009 的第 5 段是掩码手机号。"""
    quoted = re.findall(r"'((?:\\.|[^'\\])*)'", text or "")
    if len(quoted) < 5:
        return None
    return {
        "code": quoted[0],
        "url": quoted[2] if len(quoted) > 2 else "",
        "msg": quoted[4] if len(quoted) > 4 else "",
        "phone": quoted[4] if quoted[0] == SMS_NEED and len(quoted) > 4 else "",
    }


def send_sms(session) -> dict:
    """按抓到的验证页请求发短信。ticket 只从当前会话 cookie 读取。"""
    ticket = session._cookie("pt_sms_ticket") or ""
    if not ticket:
        return {"ok": False, "msg": "请重新密码登录后再发送验证码"}
    uin = (getattr(session, "_pwd_pending", None) or {}).get("uin") or session.uin or ""
    try:
        r = session.session.get(
            SEND_URL,
            params={
                "bkn": "",
                "uin": uin,
                "aid": session.pt_appid,
                "pt_sms_ticket": ticket,
            },
            headers={"Referer": LOGIN_REFERER},
            timeout=SMS_HTTP_TIMEOUT,
        )
    except Exception as exc:
        return {"ok": False, "msg": f"发送短信失败: {exc}"}
    text = r.text or ""
    if SMS_SENT in text:
        return {"ok": True, "msg": "短信已发送，请查看手机"}
    quoted = re.findall(r"'((?:\\.|[^'\\])*)'", text)
    msg = quoted[1] if len(quoted) > 1 else (text[:80] or "短信没有发出")
    return {"ok": False, "msg": msg}
