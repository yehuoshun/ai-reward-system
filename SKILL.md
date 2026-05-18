---
name: ai-reward-system
description: AI 奖励/惩罚系统 v2。支持自定义货币（工资/饼干/积分），交付自检门禁、自动复盘、生存模式。触发词：「奖励」「惩罚」「发工资」「扣工资」「加鸡腿」「扣钱」「余额」「查工资」「工资记录」「小饼干」「积分」「复盘」「checklist」「自检」「生存模式」。当用户想给 AI 奖励、惩罚、查询余额、查看记录、配置货币、跑交付自检、生成复盘报告时使用。
---

# AI 奖励系统 v2

三大增强：**交付检查门禁** → 不通过不能领奖 · **扣分自动复盘** → 每次惩罚生成根因分析 · **生存模式** → 余额为负自动进入高度谨慎状态。

## 数据文件

- 配置: `~/.openclaw/workspace/utils/ai-reward-data/reward-config.json`
- 状态: `~/.openclaw/workspace/utils/ai-reward-data/reward-state.json`

## CLI 路径

```
python3 ~/.openclaw/workspace/skills/ai-reward-system/scripts/reward-cli.py <command> [args...]
```

## 命令一览

### 核心操作
| 命令 | 说明 | 门禁 |
|------|------|------|
| `reward [金额] [原因]` | 发放奖励 | ⚠️ 需先通过 checklist |
| `penalty [金额] [原因]` | 执行惩罚 | 自动触发复盘要求 |
| `balance` | 查询余额 + 模式 + 待复盘数 | - |
| `history [条数]` | 交易记录（最新在前） | - |

### 交付检查（🔑 新增）
| 命令 | 说明 |
|------|------|
| `checklist status` | 查看自检清单状态 |
| `checklist mark <key>` | 标记单项完成 |
| `checklist mark-all` | 全部标记完成 |
| `checklist unmark <key>` | 取消单项标记 |
| `checklist pass` | 确认全部通过 → 解锁 reward |
| `checklist fail` | 重置清单（发现新问题时） |

检查项 key: `build_pass` `test_pass` `privacy_check` `doc_updated` `self_review`

### 复盘系统（🔑 新增）
| 命令 | 说明 |
|------|------|
| `review` | 生成待复盘惩罚的复盘模板，写入 memory |

### 生存模式（🔑 新增）
| 命令 | 说明 |
|------|------|
| `survival status` | 查看生存模式状态 + 7 条规则 |
| `survival rules` | 仅显示生存规则 |
| `survival check` | 手动检查并更新模式 |

### 配置
| 命令 | 说明 |
|------|------|
| `config` | 查看配置 |
| `config set <key> <value>` | 修改配置项 |
| `config reset` | 重置配置 |

新增配置项:
- `survival_threshold` (默认 0): 余额 <= 此值触发生存模式
- `auto_review_on_penalty` (默认 true): 扣钱后是否要求复盘

### 其他
| 命令 | 说明 |
|------|------|
| `init` | 初始化（首次自动） |
| `reset` | 重置余额 |

---

## 工作流程

### 🔒 奖励流程（v2 门禁版）

```
用户「奖励200」
  → 执行 reward 命令
  → 检查 checklist.passed
  → 未通过 → 返回 blocked: 'delivery_checklist_not_passed'
  → AI 告知用户：「奖励被拦截，请先跑交付自检」
  → 用户「跑自检」
  → AI 逐项检查 → checklist mark <key>
  → 全部完成 → checklist pass
  → 再次 reward → 通过 ✅
```

**AI 收到 blocked 响应后的行为：**
- 不可绕过检查，不可修改数据文件直接放行
- 引导用户走 checklist 流程
- 如果是自己刚完成的工作，主动逐项自检并标记

### 📝 扣分复盘流程

```
用户「扣 100 引入了内存泄漏」
  → 执行 penalty 100 引入了内存泄漏
  → 返回 review_required: true + review_hint
  → AI 自动执行 review 命令
  → 获取复盘模板
  → AI 填写根因分析、修复方案、预防措施
  → 写入 memory/YYYY-MM-DD.md
  → 告知用户复盘已完成
```

**关键约束：** AI 收到 `review_required: true` 后必须立即跟进 `review` 命令，不能只报余额变化就结束。

### ⚠️ 生存模式流程

```
余额 <= survival_threshold
  → 自动设置 mode: "survival"
  → 每次 balance 显示 survival_message
  → AI 行为变更：
    1. 每个操作前多自检
    2. 不确定的事先查文档
    3. 修改文件前 read 确认
    4. 命令执行前过影响范围
    5. 卡壳走完整五步
    6. 交付前跑完整 checklist
    7. 余额回正自动退出

余额 > survival_threshold
  → 自动设置 mode: "normal"
  → 恢复正常行为
```

---

## 交付自检清单

| key | 检查项 |
|-----|--------|
| `build_pass` | 构建/编译通过（build/test/curl 验证过） |
| `test_pass` | 同类问题已排查（不是只修了一个特例） |
| `privacy_check` | 隐私泄露检查（无 token/secret/key/password） |
| `doc_updated` | README.md 已同步更新 |
| `self_review` | 更优方案已想过 + 边界覆盖 |

---

## 激励语

奖励时随机：干得漂亮！老板大气！🦞 / 这波不亏，继续卷！💪 / 钱到账了，动力+100%！⚡ / 收到！下一单已经在路上了 🔥 / 好耶！今晚加个鸡腿 🍗

惩罚时随机：扣就扣吧，下次一定做好 😤 / 收到罚单……下次补回来！🦞 / 唉，牛马的命……下次注意 🔧 / 记下了，绝不再犯！💢 / 疼……但长记性了 📝

可通过 `config set motivation_enabled false` 关闭。
