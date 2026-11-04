#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""同硕教务助手 Skill 入口脚本。

仅依赖 Python 3 标准库。所有子命令向标准输出打印一行 JSON，供 WorkBuddy 模型解析。
令牌只从标准输入或环境变量读取，不出现在命令行参数中。
"""
import argparse
import datetime
import ipaddress
import json
import os
import re
import stat
import sys
import urllib.error
import urllib.parse
import urllib.request

VERSION = "1.0.0"
# 与睿学共用后端，UA 前缀保持 ruixue-skill/ 以便服务端做版本校验
USER_AGENT = "ruixue-skill/" + VERSION + " tongshuo"
API_PATH = "/npapi/open/workbuddy/v1/"
TOKEN_PATTERN = re.compile(r"^rxp_[0-9A-Za-z]{40}$")
HOST_PATTERN = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
# 服务端单次最多阻塞 50 秒，这里留出网络余量
CHAT_TIMEOUT = 65
SETUP_TIMEOUT = 10


class SkillError(Exception):
    """带稳定错误码的异常，code 与后端约定一致（见 PRD §6.1）。"""

    def __init__(self, code, message, http_status=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


def config_path():
    return os.path.join(os.path.expanduser("~"), ".tongshuo", "config.json")


def load_config():
    path = config_path()
    if not os.path.isfile(path):
        return {"current": None, "profiles": {}}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    data.setdefault("current", None)
    data.setdefault("profiles", {})
    return data


def save_config(data):
    path = config_path()
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    # 先建文件再写内容，避免出现权限过宽的窗口期
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    try:
        os.chmod(folder, stat.S_IRWXU)
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        # Windows 下 chmod 只影响只读位，用户目录默认已仅限本人访问
        pass


def mask(token):
    return (token[:8] + "****") if token else None


def normalize_domain(raw, allow_insecure_host=False):
    """把用户输入（可能是整段 URL）规范化为主机名，返回 (host, 提示信息列表)。"""
    notes = []
    text = (raw or "").strip()
    if not text:
        raise SkillError("DOMAIN_INVALID", "域名不能为空")
    if "://" not in text:
        text = "https://" + text
    parsed = urllib.parse.urlsplit(text)
    if parsed.scheme.lower() == "http":
        notes.append("已自动改用 https 访问")
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.port and parsed.port != 443:
        raise SkillError("DOMAIN_INVALID", "平台只支持 https 默认端口，请去掉端口号")
    if allow_insecure_host and host:
        return host, notes
    try:
        ipaddress.ip_address(host)
        raise SkillError("DOMAIN_INVALID", "请填写平台域名，不要填写 IP 地址")
    except ValueError:
        pass
    if host == "localhost" or not HOST_PATTERN.match(host):
        raise SkillError("DOMAIN_INVALID", "域名格式不正确，示例：xxx.webtrn.cn")
    return host, notes


def validate_token(token):
    token = (token or "").strip()
    if not TOKEN_PATTERN.match(token):
        raise SkillError("TOKEN_FORMAT", "这看起来不是个人令牌：应以 rxp_ 开头，共 44 位")
    return token


def resolve_credentials(config=None):
    """环境变量优先，其次本地配置当前 profile。返回 (domain, token, 来源)。"""
    env_domain = os.environ.get("TONGSHUO_DOMAIN", "").strip()
    env_token = os.environ.get("TONGSHUO_TOKEN", "").strip()
    if env_domain and env_token:
        host, _ = normalize_domain(env_domain, os.environ.get("TONGSHUO_ALLOW_INSECURE_HOST") == "1")
        return host, env_token, "env"
    config = config if config is not None else load_config()
    current = config.get("current")
    profile = config["profiles"].get(current) if current else None
    if not profile or not profile.get("token"):
        return None, None, None
    return current, profile["token"], "file"


def post(domain, token, action, body, timeout):
    url = "https://" + domain + API_PATH + action
    data = json.dumps(body or {}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/json; charset=utf-8")
    req.add_header("Accept", "application/json")
    req.add_header("Authorization", "Bearer " + token)
    req.add_header("User-Agent", USER_AGENT)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return parse_json(resp.read(), resp.status)
    except urllib.error.HTTPError as e:
        payload = None
        try:
            payload = json.loads(e.read().decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            pass
        raise to_error(e.code, payload)
    except urllib.error.URLError as e:
        raise SkillError("UNREACHABLE", "无法访问该域名，请核对地址，或确认当前网络能打开平台（%s）" % e.reason)
    except TimeoutError:
        raise SkillError("UNREACHABLE", "连接平台超时，请稍后重试")


def parse_json(raw, status):
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise SkillError("NOT_RUIXUE", "该域名未开放 WorkBuddy 接入，请联系平台管理员升级或开启", status)
    if not isinstance(payload, dict):
        raise SkillError("NOT_RUIXUE", "该域名未开放 WorkBuddy 接入，请联系平台管理员升级或开启", status)
    return payload


# 与后端错误码对应的用户提示（PRD §8.4）；后端 message 仅作兜底
ERROR_HINTS = {
    "TOKEN_INVALID": "令牌无效、已停用或不属于该站点，请到平台右上角「个人令牌」重新生成",
    "TOKEN_EXPIRED": "令牌已过期，请到平台重新生成",
    "SITE_DISABLED": "贵单位暂未开启外部智能体接入，请联系管理员在站点配置中开启",
    "SCOPE_DENIED": "当前令牌为只读权限，不能执行修改操作；如需修改请到平台操作或生成读写令牌",
    "RATE_LIMITED": "请求过于频繁，请稍后再试",
    "SKILL_OUTDATED": "Skill 版本过旧，请在 SkillHub 更新「同硕教务助手」",
}


def to_error(status, payload):
    code = (payload or {}).get("code") if isinstance(payload, dict) else None
    message = (payload or {}).get("message") if isinstance(payload, dict) else None
    if not code:
        code = {401: "TOKEN_INVALID", 403: "SITE_DISABLED", 404: "NOT_RUIXUE",
                426: "SKILL_OUTDATED", 429: "RATE_LIMITED"}.get(status, "SERVER_ERROR")
    if code == "NOT_RUIXUE":
        message = "该域名未开放 WorkBuddy 接入，请联系平台管理员升级或开启"
    hint = ERROR_HINTS.get(code) or message or ("平台返回错误（HTTP %s）" % status)
    return SkillError(code, hint, status)


def require_credentials():
    domain, token, source = resolve_credentials()
    if not domain:
        raise SkillError("UNCONFIGURED", "尚未配置同硕平台，请先按引导完成配置")
    return domain, token, source


def cmd_status(args):
    domain, token, source = resolve_credentials()
    if not domain:
        return {"status": "unconfigured", "version": VERSION}
    return {"status": "configured", "domain": domain, "tokenPrefix": mask(token),
            "source": source, "version": VERSION}


def read_token_from_stdin():
    if sys.stdin is None or sys.stdin.isatty():
        raise SkillError("TOKEN_FORMAT", "请通过标准输入传入令牌，例如：echo <令牌> | tongshuo.py setup --domain xxx")
    return validate_token(sys.stdin.readline())


def cmd_setup(args):
    host, notes = normalize_domain(args.domain, args.allow_insecure_host)
    if args.use_env:
        token = validate_token(os.environ.get("TONGSHUO_TOKEN", ""))
    else:
        token = read_token_from_stdin()
    who = post(host, token, "whoami", {}, SETUP_TIMEOUT)
    result = {"status": "verified", "domain": host, "tokenPrefix": mask(token), "notes": notes,
              "whoami": who, "saved": False}
    if args.use_env:
        # 环境变量方式：只做自检，不落盘
        result["notes"].append("正在使用环境变量中的令牌，未写入本地配置")
        return result
    config = load_config()
    config["profiles"][host] = {
        "token": token,
        "siteName": who.get("siteName"),
        "loginId": who.get("loginId"),
        "savedAt": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    config["current"] = host
    save_config(config)
    result["saved"] = True
    return result


def cmd_whoami(args):
    domain, token, _ = require_credentials()
    who = post(domain, token, "whoami", {}, SETUP_TIMEOUT)
    who["domain"] = domain
    return who


def cmd_chat(args):
    domain, token, _ = require_credentials()
    body = {"message": args.message}
    if args.conversation:
        body["conversationId"] = args.conversation
    return post(domain, token, "chat", body, CHAT_TIMEOUT)


def cmd_result(args):
    domain, token, _ = require_credentials()
    return post(domain, token, "result", {"conversationId": args.conversation}, CHAT_TIMEOUT)


def cmd_confirm(args):
    domain, token, _ = require_credentials()
    body = {"conversationId": args.conversation, "confirmId": args.confirm_id,
            "accepted": args.accept == "yes"}
    return post(domain, token, "confirm", body, CHAT_TIMEOUT)


def cmd_use(args):
    host, _ = normalize_domain(args.domain, True)
    config = load_config()
    if host not in config["profiles"]:
        raise SkillError("PROFILE_NOT_FOUND", "尚未保存该站点，请先执行配置")
    config["current"] = host
    save_config(config)
    return {"status": "switched", "domain": host}


def cmd_list(args):
    config = load_config()
    items = [{"domain": d, "siteName": p.get("siteName"), "loginId": p.get("loginId"),
              "tokenPrefix": mask(p.get("token")), "current": d == config.get("current")}
             for d, p in config["profiles"].items()]
    return {"profiles": items}


def cmd_reset(args):
    config = load_config()
    if args.domain:
        host, _ = normalize_domain(args.domain, True)
        removed = [host] if config["profiles"].pop(host, None) else []
        if config.get("current") == host:
            config["current"] = next(iter(config["profiles"]), None)
    else:
        removed = list(config["profiles"].keys())
        config = {"current": None, "profiles": {}}
    save_config(config)
    return {"status": "reset", "removed": removed, "current": config.get("current")}


def build_parser():
    parser = argparse.ArgumentParser(prog="tongshuo.py", description="同硕教务助手")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="查看配置状态")
    p = sub.add_parser("setup", help="配置域名与令牌（令牌从标准输入读取）")
    p.add_argument("--domain", required=True)
    p.add_argument("--use-env", action="store_true", help="改用环境变量 TONGSHUO_TOKEN，只自检不保存")
    p.add_argument("--allow-insecure-host", action="store_true", help=argparse.SUPPRESS)
    sub.add_parser("whoami", help="查看当前连接的站点与账号")
    p = sub.add_parser("chat", help="向同硕平台智能体提问")
    p.add_argument("--message", required=True)
    p.add_argument("--conversation")
    p = sub.add_parser("result", help="取回仍在执行的本轮结果")
    p.add_argument("--conversation", required=True)
    p = sub.add_parser("confirm", help="确认或拒绝待执行的写操作")
    p.add_argument("--conversation", required=True)
    p.add_argument("--confirm-id", required=True)
    p.add_argument("--accept", required=True, choices=["yes", "no"])
    p = sub.add_parser("use", help="切换已保存的站点")
    p.add_argument("--domain", required=True)
    sub.add_parser("list", help="列出已保存的站点")
    p = sub.add_parser("reset", help="删除本地配置")
    p.add_argument("--domain")
    return parser


COMMANDS = {
    "status": cmd_status, "setup": cmd_setup, "whoami": cmd_whoami, "chat": cmd_chat,
    "result": cmd_result, "confirm": cmd_confirm, "use": cmd_use, "list": cmd_list,
    "reset": cmd_reset,
}


def emit(obj):
    # Windows 控制台默认 GBK，统一按 UTF-8 输出，避免中文乱码
    sys.stdout.buffer.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
    sys.stdout.flush()


def main(argv=None):
    args = build_parser().parse_args(argv)
    if getattr(args, "message", None) is not None and len(args.message) > 2000:
        emit({"ok": False, "code": "MESSAGE_TOO_LONG", "message": "单次提问不超过 2000 字，请拆分后再问"})
        return 2
    try:
        result = COMMANDS[args.command](args)
    except SkillError as e:
        emit({"ok": False, "code": e.code, "message": e.message, "httpStatus": e.http_status})
        return 1
    result["ok"] = True
    emit(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
