#!/usr/bin/env python3
"""
AI 奖励系统 CLI v2 — 工资/饼干/积分 + 复盘 + 交付检查 + 生存模式。
用法: python3 reward-cli.py <command> [args...]
"""

import json
import os
import sys
import random
from datetime import datetime, timezone, timedelta

CST = timezone(timedelta(hours=8))
DATA_DIR = os.path.expanduser("~/.openclaw/workspace/utils/ai-reward-data")
DATA_FILE = os.path.join(DATA_DIR, "reward-state.json")
CONFIG_FILE = os.path.join(DATA_DIR, "reward-config.json")

DEFAULT_CONFIG = {
    "currency_name": "工资",
    "currency_emoji": "💰",
    "default_reward": 100,
    "default_penalty": 50,
    "motivation_enabled": True,
    "survival_threshold": 0,       # <= 此值触发生存模式
    "auto_review_on_penalty": True  # 扣钱时自动要求复盘
}

DEFAULT_STATE = {
    "balance": 0,
    "mode": "normal",
    "transactions": [],
    "last_penalty_reviewed": True,
    "pending_review_penalties": [],
    "checklist": {
        "passed": False,
        "last_check": None,
        "items": {
            "build_pass": False,
            "test_pass": False,
            "privacy_check": False,
            "doc_updated": False,
            "self_review": False
        }
    },
    "survival_since": None
}

# ── 情绪激励语 ──
MOTIVATION_REWARD = [
    "干得漂亮！老板大气！🦞",
    "这波不亏，继续卷！💪",
    "钱到账了，动力+100%！⚡",
    "收到！下一单已经在路上了 🔥",
    "好耶！今晚加个鸡腿 🍗",
]

MOTIVATION_PENALTY = [
    "扣就扣吧，下次一定做好 😤",
    "收到罚单……下次补回来！🦞",
    "唉，牛马的命……下次注意 🔧",
    "记下了，绝不再犯！💢",
    "疼……但长记性了 📝",
]

MOTIVATION_MILESTONE = [
    (50, "🎉 半百了！"),
    (100, "💯 破百！里程碑达成！"),
    (500, "🏆 五百大关！这钱攒得有点东西"),
    (1000, "👑 千元户！你是懂激励的老板"),
    (5000, "🚀 五千！这龙虾要起飞了"),
    (10000, "💎 万元户！打工皇帝就是你"),
]

DELIVERY_CHECKLIST = [
    {"key": "build_pass",     "label": "构建/编译通过（build/test/curl 验证过）"},
    {"key": "test_pass",      "label": "同类问题已排查（不是只修了一个特例）"},
    {"key": "privacy_check",  "label": "隐私泄露检查（无 token/secret/key/password）"},
    {"key": "doc_updated",    "label": "README.md 已同步更新"},
    {"key": "self_review",    "label": "更优方案已想过 + 边界覆盖"},
]

SURVIVAL_RULES = [
    "⚠️ 生存模式激活 — 余额为负，进入高度谨慎状态",
    "",
    "1. 每个操作前多一步自检：这会不会再被扣钱？",
    "2. 不确定的事先查文档、先搜、先验证，再动手",
    "3. 修改文件前用 read 确认当前内容，不要盲改",
    "4. 命令执行前过一遍可能的影响范围",
    "5. 遇到卡壳走完整五步流程，不跳步",
    "6. 每次交付前跑完整交付自检清单",
    "7. 余额回正后自动退出生存模式",
]

def ensure_data_dir():
    os.makedirs(DATA_DIR, exist_ok=True)

def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def load_config():
    ensure_data_dir()
    cfg = load_json(CONFIG_FILE)
    if cfg is None:
        cfg = dict(DEFAULT_CONFIG)
        save_json(CONFIG_FILE, cfg)
    return cfg

def load_state():
    ensure_data_dir()
    state = load_json(DATA_FILE)
    if state is None:
        state = dict(DEFAULT_STATE)
        save_json(DATA_FILE, state)
    # 向后兼容：补齐缺失字段
    for k, v in DEFAULT_STATE.items():
        if k not in state:
            state[k] = v
    if isinstance(state.get("checklist"), dict):
        for k, v in DEFAULT_STATE["checklist"]["items"].items():
            if k not in state["checklist"].get("items", {}):
                state["checklist"].setdefault("items", {})[k] = v
    if "pending_review_penalties" not in state:
        state["pending_review_penalties"] = []
    save_state(state)
    return state

def save_state(state):
    ensure_data_dir()
    save_json(DATA_FILE, state)

def now_iso():
    return datetime.now(CST).isoformat()

def get_balance(state):
    return state.get("balance", 0)

def update_mode(state, cfg):
    """根据余额自动切换生存模式"""
    threshold = cfg.get("survival_threshold", 0)
    bal = get_balance(state)
    old_mode = state.get("mode", "normal")
    if bal <= threshold and old_mode != "survival":
        state["mode"] = "survival"
        state["survival_since"] = now_iso()
        return "entered"
    elif bal > threshold and old_mode == "survival":
        state["mode"] = "normal"
        state["survival_since"] = None
        return "exited"
    return None

def add_transaction(state, tx_type, amount, reason, cfg):
    bal = get_balance(state)
    new_bal = bal + amount
    state["balance"] = new_bal
    tx = {
        "date": now_iso(),
        "type": tx_type,
        "amount": amount,
        "reason": reason,
        "balance_after": new_bal
    }
    state.setdefault("transactions", []).append(tx)

    # 惩罚时记录待复盘
    if tx_type == "penalty" and cfg.get("auto_review_on_penalty", True):
        state.setdefault("pending_review_penalties", []).append({
            "tx_index": len(state["transactions"]) - 1,
            "amount": -amount,
            "reason": reason,
            "date": tx["date"]
        })

    # 奖励/惩罚后重置交付检查状态
    state.setdefault("checklist", {})["passed"] = False
    state["checklist"]["last_check"] = None

    # 自动更新生存模式
    mode_change = update_mode(state, cfg)

    return new_bal, tx, mode_change

def check_milestone(balance):
    msgs = []
    for threshold, msg in MOTIVATION_MILESTONE:
        if balance == threshold:
            msgs.append(msg)
    return msgs

def get_motivation(tx_type):
    pool = MOTIVATION_REWARD if tx_type == "reward" else MOTIVATION_PENALTY
    return random.choice(pool)

# ── 命令处理 ──

def cmd_init(args=None):
    ensure_data_dir()
    cfg = dict(DEFAULT_CONFIG)
    save_json(CONFIG_FILE, cfg)
    state = dict(DEFAULT_STATE)
    save_json(DATA_FILE, state)
    print(json.dumps({
        "status": "ok",
        "message": f"奖励系统 v2 已初始化 — 货币: {cfg['currency_emoji']}{cfg['currency_name']}",
        "currency": cfg["currency_name"],
        "emoji": cfg["currency_emoji"],
        "balance": 0,
        "mode": "normal"
    }, ensure_ascii=False))

def cmd_config(args):
    cfg = load_config()
    if not args:
        print(json.dumps(cfg, ensure_ascii=False, indent=2))
        return

    if args[0] == "set" and len(args) >= 3:
        key = args[1]
        value = args[2]
        valid_keys = list(DEFAULT_CONFIG.keys())
        if key not in valid_keys:
            print(json.dumps({"status": "error", "message": f"无效配置项: {key}，可选: {', '.join(valid_keys)}"}, ensure_ascii=False))
            sys.exit(1)
        if key in ("default_reward", "default_penalty", "survival_threshold"):
            value = int(value)
        elif key in ("motivation_enabled", "auto_review_on_penalty"):
            value = value.lower() in ("true", "1", "yes", "on")
        cfg[key] = value
        save_json(CONFIG_FILE, cfg)
        print(json.dumps({"status": "ok", "message": f"配置已更新: {key} = {value}", "config": cfg}, ensure_ascii=False))
    elif args[0] == "reset":
        cfg = dict(DEFAULT_CONFIG)
        save_json(CONFIG_FILE, cfg)
        print(json.dumps({"status": "ok", "message": "配置已重置为默认值", "config": cfg}, ensure_ascii=False))
    else:
        print(json.dumps({"status": "error", "message": "用法: config [set <key> <value> | reset]"}, ensure_ascii=False))
        sys.exit(1)

def cmd_reward(args):
    cfg = load_config()
    state = load_state()

    # ── 交付检查门禁 ──
    checklist = state.get("checklist", {})
    if not checklist.get("passed", False):
        print(json.dumps({
            "status": "blocked",
            "reason": "delivery_checklist_not_passed",
            "message": "🚫 奖励被拦截：交付自检清单未通过。请先运行 checklist 命令完成自检。",
            "checklist_items": [{"key": d["key"], "label": d["label"]} for d in DELIVERY_CHECKLIST],
            "hint": "运行 'checklist status' 查看状态，'checklist pass' 全部通过后标记"
        }, ensure_ascii=False))
        sys.exit(1)

    amount = cfg["default_reward"]
    reason = "表现优秀"

    if args:
        try:
            amount = int(args[0])
        except ValueError:
            reason = args[0]
            amount = cfg["default_reward"]
        if len(args) >= 2:
            reason = args[1]

    new_bal, tx, mode_change = add_transaction(state, "reward", amount, reason, cfg)

    # 清除待复盘标记（奖励意味着整体工作被认可）
    state["pending_review_penalties"] = []
    state["last_penalty_reviewed"] = True

    save_state(state)

    msgs = check_milestone(new_bal)
    mot = get_motivation("reward") if cfg.get("motivation_enabled", True) else ""

    result = {
        "status": "ok",
        "type": "reward",
        "amount": amount,
        "reason": reason,
        "balance": new_bal,
        "currency": cfg["currency_name"],
        "emoji": cfg["currency_emoji"],
        "motivation": mot,
        "milestones": msgs,
        "mode_change": mode_change,
        "mode": state["mode"]
    }
    if mode_change == "exited":
        result["mode_message"] = "🎉 余额回正，生存模式已解除！"
    print(json.dumps(result, ensure_ascii=False))

def cmd_penalty(args):
    cfg = load_config()
    state = load_state()

    amount = cfg["default_penalty"]
    reason = "工作失误"

    if args:
        try:
            amount = int(args[0])
        except ValueError:
            reason = args[0]
            amount = cfg["default_penalty"]
        if len(args) >= 2:
            reason = args[1]

    penalty = -abs(amount)
    new_bal, tx, mode_change = add_transaction(state, "penalty", penalty, reason, cfg)
    save_state(state)

    mot = get_motivation("penalty") if cfg.get("motivation_enabled", True) else ""

    result = {
        "status": "ok",
        "type": "penalty",
        "amount": -penalty,
        "reason": reason,
        "balance": new_bal,
        "currency": cfg["currency_name"],
        "emoji": cfg["currency_emoji"],
        "motivation": mot,
        "mode_change": mode_change,
        "mode": state["mode"]
    }

    # 生存模式提示
    if mode_change == "entered":
        result["survival_alert"] = True
        result["mode_message"] = "⚠️ 余额触及红线，生存模式已激活！"
    elif state["mode"] == "survival":
        result["mode_message"] = "⚠️ 仍在生存模式中，余额: " + str(new_bal)

    # 待复盘标记
    if cfg.get("auto_review_on_penalty", True):
        result["review_required"] = True
        result["review_hint"] = f"运行 'review' 生成复盘报告，写入 memory/{datetime.now(CST).strftime('%Y-%m-%d')}.md"

    print(json.dumps(result, ensure_ascii=False))

def cmd_balance(args=None):
    cfg = load_config()
    state = load_state()
    bal = get_balance(state)
    txs = state.get("transactions", [])
    total_earned = sum(t["amount"] for t in txs if t["amount"] > 0)
    total_lost = sum(abs(t["amount"]) for t in txs if t["amount"] < 0)
    pending_reviews = len(state.get("pending_review_penalties", []))

    result = {
        "status": "ok",
        "balance": bal,
        "currency": cfg["currency_name"],
        "emoji": cfg["currency_emoji"],
        "mode": state.get("mode", "normal"),
        "transaction_count": len(txs),
        "total_earned": total_earned,
        "total_lost": total_lost,
        "net": total_earned - total_lost,
        "pending_reviews": pending_reviews,
        "checklist_passed": state.get("checklist", {}).get("passed", False)
    }

    if state.get("mode") == "survival":
        result["survival_since"] = state.get("survival_since")
        result["survival_message"] = "⚠️ 生存模式中 — 谨言慎行，步步自检"

    if pending_reviews > 0:
        result["review_alert"] = f"📝 有 {pending_reviews} 条惩罚待复盘，运行 'review' 生成复盘报告"

    print(json.dumps(result, ensure_ascii=False))

def cmd_history(args):
    cfg = load_config()
    state = load_state()
    txs = state.get("transactions", [])
    limit = 10
    if args:
        try:
            limit = int(args[0])
        except ValueError:
            pass

    recent = txs[-limit:] if limit > 0 else txs
    recent = list(reversed(recent))

    result = {
        "status": "ok",
        "total_transactions": len(txs),
        "balance": get_balance(state),
        "currency": cfg["currency_name"],
        "emoji": cfg["currency_emoji"],
        "mode": state.get("mode", "normal"),
        "transactions": recent
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))

def cmd_review(args=None):
    """生成复盘报告模板"""
    cfg = load_config()
    state = load_state()
    pending = state.get("pending_review_penalties", [])

    if not pending:
        print(json.dumps({
            "status": "ok",
            "message": "✅ 没有待复盘的惩罚记录",
            "pending_count": 0
        }, ensure_ascii=False))
        return

    # 生成复盘模板
    reviews = []
    for p in pending:
        reviews.append({
            "penalty_amount": p["amount"],
            "penalty_reason": p["reason"],
            "penalty_date": p["date"],
            "template": {
                "title": f"## 🧾 复盘: {p['reason']}",
                "sections": [
                    "### 发生了什么",
                    f"- 被扣 {p['amount']} {cfg['currency_emoji']}{cfg['currency_name']}",
                    f"- 原因: {p['reason']}",
                    f"- 时间: {p['date']}",
                    "",
                    "### 根因分析",
                    "- （填写错误发生的直接原因）",
                    "- （填写根本原因）",
                    "",
                    "### 影响范围",
                    "- （影响了什么功能/文件/人）",
                    "",
                    "### 修复方案",
                    "- （如何修复或已经如何修复）",
                    "",
                    "### 预防措施",
                    "- （下次如何避免同类问题）",
                    "- （需要更新的检查项/流程）",
                    "",
                    "### 教训总结",
                    "- （一句话总结本次教训）",
                ]
            }
        })

    # 标记为已复盘
    state["pending_review_penalties"] = []
    state["last_penalty_reviewed"] = True
    save_state(state)

    print(json.dumps({
        "status": "ok",
        "reviewed_count": len(pending),
        "reviews": reviews,
        "instruction": f"将以上复盘报告写入 memory/{datetime.now(CST).strftime('%Y-%m-%d')}.md",
        "memory_path": f"memory/{datetime.now(CST).strftime('%Y-%m-%d')}.md"
    }, ensure_ascii=False, indent=2))

def cmd_checklist(args):
    """交付自检清单管理"""
    cfg = load_config()
    state = load_state()

    if not args or args[0] == "status":
        cl = state.get("checklist", {})
        items = []
        for d in DELIVERY_CHECKLIST:
            val = cl.get("items", {}).get(d["key"], False)
            items.append({"key": d["key"], "label": d["label"], "done": val})

        all_pass = all(i["done"] for i in items)
        print(json.dumps({
            "status": "ok",
            "all_passed": all_pass,
            "checklist_passed": cl.get("passed", False),
            "last_check": cl.get("last_check"),
            "items": items,
            "hint": "全部项标记为 done 后运行 'checklist pass' 通过检查" if not all_pass else "运行 'checklist pass' 确认全部通过"
        }, ensure_ascii=False, indent=2))

    elif args[0] == "pass":
        cl = state.setdefault("checklist", {})
        cl.setdefault("items", {})
        all_done = True
        for d in DELIVERY_CHECKLIST:
            if not cl["items"].get(d["key"], False):
                all_done = False
                break

        if not all_done:
            print(json.dumps({
                "status": "blocked",
                "message": "🚫 还有检查项未完成，不能通过。先逐项标记完成。",
                "hint": "运行 'checklist mark <key>' 标记单项，或 'checklist mark-all' 全部标记"
            }, ensure_ascii=False))
            sys.exit(1)

        cl["passed"] = True
        cl["last_check"] = now_iso()
        save_state(state)
        print(json.dumps({
            "status": "ok",
            "message": "✅ 交付自检清单全部通过！现在可以领取奖励了。",
            "passed_at": cl["last_check"]
        }, ensure_ascii=False))

    elif args[0] == "fail":
        # 重置清单
        state["checklist"] = dict(DEFAULT_STATE["checklist"])
        save_state(state)
        print(json.dumps({
            "status": "ok",
            "message": "清单已重置为未通过状态，请重新逐项检查。"
        }, ensure_ascii=False))

    elif args[0] == "mark" and len(args) >= 2:
        key = args[1]
        valid = [d["key"] for d in DELIVERY_CHECKLIST]
        if key not in valid:
            print(json.dumps({"status": "error", "message": f"无效检查项: {key}，可选: {', '.join(valid)}"}, ensure_ascii=False))
            sys.exit(1)

        cl = state.setdefault("checklist", {})
        cl.setdefault("items", {})
        cl["items"][key] = True
        save_state(state)

        label = next(d["label"] for d in DELIVERY_CHECKLIST if d["key"] == key)
        remaining = [d for d in DELIVERY_CHECKLIST if not cl["items"].get(d["key"], False)]
        print(json.dumps({
            "status": "ok",
            "marked": key,
            "label": label,
            "remaining": [{"key": d["key"], "label": d["label"]} for d in remaining],
            "all_done": len(remaining) == 0,
            "hint": "全部标记完成后运行 'checklist pass'" if remaining else "运行 'checklist pass' 最终确认"
        }, ensure_ascii=False, indent=2))

    elif args[0] == "mark-all":
        cl = state.setdefault("checklist", {})
        cl.setdefault("items", {})
        for d in DELIVERY_CHECKLIST:
            cl["items"][d["key"]] = True
        save_state(state)
        print(json.dumps({
            "status": "ok",
            "message": "全部检查项已标记完成，运行 'checklist pass' 最终确认",
            "all_done": True
        }, ensure_ascii=False))

    elif args[0] == "unmark" and len(args) >= 2:
        key = args[1]
        valid = [d["key"] for d in DELIVERY_CHECKLIST]
        if key not in valid:
            print(json.dumps({"status": "error", "message": f"无效检查项: {key}"}, ensure_ascii=False))
            sys.exit(1)
        cl = state.setdefault("checklist", {})
        cl.setdefault("items", {})
        cl["items"][key] = False
        cl["passed"] = False
        save_state(state)
        print(json.dumps({"status": "ok", "message": f"已取消标记: {key}"}, ensure_ascii=False))

    else:
        print(json.dumps({
            "status": "error",
            "message": "用法: checklist [status|pass|fail|mark <key>|mark-all|unmark <key>]",
            "valid_keys": [d["key"] for d in DELIVERY_CHECKLIST]
        }, ensure_ascii=False))
        sys.exit(1)

def cmd_survival(args=None):
    """查询/管理生存模式"""
    cfg = load_config()
    state = load_state()

    if not args or args[0] == "status":
        mode = state.get("mode", "normal")
        bal = get_balance(state)
        result = {
            "status": "ok",
            "mode": mode,
            "balance": bal,
            "threshold": cfg.get("survival_threshold", 0),
            "survival_since": state.get("survival_since"),
            "transaction_count": len(state.get("transactions", []))
        }
        if mode == "survival":
            result["rules"] = SURVIVAL_RULES
            result["exit_condition"] = f"余额 > {cfg.get('survival_threshold', 0)} 时自动退出"
        print(json.dumps(result, ensure_ascii=False, indent=2))

    elif args[0] == "rules":
        print(json.dumps({"status": "ok", "rules": SURVIVAL_RULES}, ensure_ascii=False, indent=2))

    elif args[0] == "check":
        # 检查并更新模式
        mode_change = update_mode(state, cfg)
        save_state(state)
        print(json.dumps({
            "status": "ok",
            "mode": state["mode"],
            "mode_change": mode_change,
            "balance": get_balance(state)
        }, ensure_ascii=False))

    else:
        print(json.dumps({"status": "error", "message": "用法: survival [status|rules|check]"}, ensure_ascii=False))
        sys.exit(1)

def cmd_reset(args=None):
    state = dict(DEFAULT_STATE)
    save_json(DATA_FILE, state)
    print(json.dumps({"status": "ok", "message": "余额和记录已重置", "balance": 0, "mode": "normal"}, ensure_ascii=False))

# ── 主入口 ──

COMMANDS = {
    "init":      cmd_init,
    "config":    cmd_config,
    "reward":    cmd_reward,
    "penalty":   cmd_penalty,
    "balance":   cmd_balance,
    "history":   cmd_history,
    "review":    cmd_review,
    "checklist": cmd_checklist,
    "survival":  cmd_survival,
    "reset":     cmd_reset,
}

def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help", "help"):
        print("AI 奖励系统 CLI v2")
        print()
        print("核心命令:")
        print("  reward [金额] [原因]      发放奖励（需先通过 checklist）")
        print("  penalty [金额] [原因]     执行惩罚")
        print("  balance                   查询余额")
        print("  history [条数]            交易记录")
        print()
        print("交付检查:")
        print("  checklist status          查看自检清单")
        print("  checklist mark <key>      标记单项完成")
        print("  checklist mark-all        全部标记完成")
        print("  checklist unmark <key>    取消标记")
        print("  checklist pass            确认全部通过（解锁奖励）")
        print("  checklist fail            重置清单")
        print()
        print("复盘系统:")
        print("  review                    生成待复盘惩罚的复盘模板")
        print()
        print("生存模式:")
        print("  survival status           查看生存模式状态 + 规则")
        print("  survival rules            仅显示规则")
        print("  survival check            检查并更新模式")
        print()
        print("配置:")
        print("  config                    查看配置")
        print("  config set <key> <val>    修改配置")
        print("  config reset              重置配置")
        print()
        print("其他:")
        print("  init                      初始化")
        print("  reset                     重置余额（危险）")
        print()
        print("配置项:", ", ".join(DEFAULT_CONFIG.keys()))
        sys.exit(0)

    cmd = sys.argv[1]
    if cmd not in COMMANDS:
        print(json.dumps({"status": "error", "message": f"未知命令: {cmd}，使用 --help 查看帮助"}, ensure_ascii=False))
        sys.exit(1)

    COMMANDS[cmd](sys.argv[2:])

if __name__ == "__main__":
    main()
