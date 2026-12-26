# 个人无感自动记账系统 — 完整需求与规格文档（PRD v3.0）

| 项目 | 内容 |
| --- | --- |
| 文档状态 | **定稿 v3.0**（2026-12-27，含方案 A 补丁） |
| 修订基础 | 《PRD v2.2》全文 + 评审意见 45 条 + 最终决策 |
| 核心策略 | **不改 `AutoAccounting` 源码、不重新编译 APK**；手机端用其内置 WebDAV 自动备份，后端每日定时拉取解析入库；后端作为唯一规则与统计权威；展示端为同源部署的极简 Vue 3 PWA |
| 同步节奏 | **方案 A（按需同步）**：不要求每天打开 App；看账/周度抽检/月末复盘前打开一次 `AutoAccounting` 再退出到后台触发 WebDAV 备份，PWA 手动「立即同步」或等次日 04:10 定时拉取；手机端开启「全自动记账」静默入账 |
| 目标平台 | 手机：小米 / HyperOS（Android），`AutoAccounting 4.0.1`，**免 Root OCR 模式**；服务端：Ubuntu 2C2G + Nginx + HTTPS + Python 3.11+；展示端：Vue 3 PWA（现代 Chrome / Edge / 手机浏览器） |
| 数据口径 | `biz_date = (pay_time − 4h).date()`，全部业务日期/统计/预算/对账/周期任务只认 `biz_date` |
| 时区 | 全链路强制 `TZ=Asia/Shanghai`；接口时间统一带 `+08:00` 偏移 |

---

## 修订摘要（v2.2 → v3.0 决策落地）

| 编号 | v2.2 评审问题 | v3.0 落地结论 | 对应章节 |
| --- | --- | --- | --- |
| 01/02/05 | 采集端无 Webhook、无通知回调、MacroDroid 备选模糊 | 采用**路线 B**：保留 AutoAccounting 自带记账能力（静默入账，不弹确认窗）；手机端 WebDAV 自动备份 → 后端每日拉取/手动触发/手动上传；**删除 `POST /ingest` 与 MacroDroid** | §2、§4、§8 |
| 03 | 微信/支付宝采集依赖 Hook、缺前置条件 | 主力机不 Root，默认 **OCR 模式**；列出 Xposed / LSPatch / OCR 三模式前置条件与权限（含 `SYSTEM_ALERT_WINDOW`）；LSPatch 仅作备选评估 | §3 |
| 04 | 手机端 AutoRule 与后端规则重叠 | 手机端只抓原始字段；`tx_type` 判定、分类规则、自定义分类、改账、统计全部收敛到后端 + PWA | §2.3、§6 |
| 06 | 工作量估算与 3 天试点不现实 | 删除「约 400 行」承诺；按功能点里程碑交付；试点周期 **≥ 1 个完整自然月** | §11 |
| 15 | PWA 功能规格空白、4 张卡未定义 | 给出 9 个页面/模块与 4 张体感卡定义、空/加载/错误态与 PWA 基础配置 | §9 |
| 07/33 | 缺手工记账/删除/解锁/dry_run | 新增 `POST /bills`（任意历史日期补录）、`DELETE /bills/{id}` 软删、`restore`、`PATCH` 解锁与 `reclassify dry_run` | §8、§7 |
| 08 | 周度抽检流程缺失 | 固定谓词 + `reviewed_at` 回写 + 页面流程 | §4.6、§9 |
| 09/18/32 | CSV 对账闭环与枚举缺陷 | 可选触发、多次导出互不影响、**不限制文件大小**；多重集计数 Diff（漏记 + 多记）；枚举补齐 `channel:csv/other`、`rule_source:import` | §4.5、§8.5 |
| 10/17/27 | `tx_type` 无规则、代付语义冲突、方向与冲抵未定义 | 「先 `tx_type` 后分类」；`tx_type_rules` 补齐；代付/AA 48h 候选提示；`direction×tx_type` 表级 CHECK；跨月退款计入发生月 | §4.3、§5、§7 |
| 11/25/26 | 观察模式默认值矛盾、预算生命周期与安全线缺口 | `observation_mode DEFAULT 0`，首次初始化首月置 1，次月 1 日 04:00 自动关闭；剩余预算公式含周期预留与 `max(0, ·)` | §4.8、§5.4 |
| 12 | 缺账户维度 | `bills` 增可空 `account_from` / `account_to` | §7 |
| 13 | 无同步掉线告警 | `sync_runs` / `sync_state`；连续 2 次定时失败、超过 36–48h（默认 40h）未成功拉取、或最新备份包文件时间戳过期（24–720h，默认 168h），发**邮件**告警（仅邮箱，无其它通知渠道）；PWA 展示最后同步时间与异常横幅 | §4.9、§8.3 |
| 14/41 | 备份范围、ICP 前置 | **不设计异机容灾/防丢失体系**，仅基础 SQLite + `GET /export`；服务器已完成 ICP 备案，PRD 不再列备案前置 | §2.4、§8.10、§10 |
| 16 | 非功能与验收标准缺失 | 给出量化验收指标（P95 < 300ms 等） | §10.5 |
| 19/20/21 | 缺兜底分类、L0 无优先级、L2 时段空档 | 新增 `other`（elastic）且 `category_code NOT NULL`；L0 支持 `priority/exclude`；L2 24 小时无缝覆盖 | §5.3、§6 |
| 22 | 04:00 切日未贯穿 | `meal_date` 更名 `biz_date`，统计/对账/Cron/预算统一口径 | §5.1 |
| 23/34 | 周期账单双计与语义缺失 | Cron 仅兜底：入账前查近期同分类近似金额记录；支持 1–31 与 `-1`（月末）、`next_run_at`；错过不追溯 | §4.7 |
| 24 | 去重公式误合并/漏防 | 优先 `external_txn_id` 幂等；无单号时窗口内只标 `possible_duplicate_of`，不丢单 | §4.2 |
| 28 | 乐观入账时序矛盾 | 统一为 **「入库即写，手机端静默入账，修正统一在 PWA 后验完成」**（§3.2 全自动记账；不逐笔弹窗） | §4.4 |
| 29–31/35 | 接口契约与认证缺口 | 全接口 JSON 示例；统一错误体与错误码；Cookie 登录 + API Key；同源 CORS | §8 |
| 36–40/42–45 | 数据模型、时区、隐私、部署、术语 | 补字段/审计表/迁移表/索引；脱敏与保留期；单 worker、WAL、busy_timeout；统一术语表 | §7、§10、§12 |

---

## 1. 目标、范围与术语

### 1.1 目标

在**不改 `AutoAccounting` 源码、不重编 APK、小米手机不 Root** 的前提下，实现个人日常消费的自动归集、分类与月度复盘：

1. 手机端持续采集支付账单，保存在 `AutoAccounting` 本地库，并通过其内置 WebDAV 自动备份上传备份包。
2. 后端每日定时（及手动）从 WebDAV 拉取最新备份包，解析 `auto.db`，完成脱敏、去重、`tx_type` 判定、分类、入库。
3. 后端 + PWA 作为唯一规则与统计权威：支持自定义分类、手工记账/任意日期补录、概率性记录的人工抽检、月度预算与观察模式、可选的月末 CSV 差异对账。
4. 所有统计、预算、周期任务、对账均以 `biz_date`（04:00 切日）为唯一日期口径。

### 1.2 范围（In Scope）

- Android 侧：`AutoAccounting 4.0.1` 安装、权限、OCR 模式配置、WebDAV 自动备份配置与操作指引（不涉及 Android 源码修改）。
- 服务端：FastAPI + SQLite 后端，WebDAV 拉取与备份包解析、规则引擎（`rules.yaml`）、去重、账单 CRUD、统计、预算、周期账单、CSV 对账、分类管理、导出、登录鉴权、同步状态告警、结构化日志。
- 展示端：同源部署的 Vue 3 PWA（9 个页面/模块，见 §9）。
- 交付物：完整 DDL、接口契约与 JSON 示例、`rules.yaml` 结构与样例、部署与验收说明。

### 1.3 非目标（Out of Scope）

- 不编译、不修改、不打包 `AutoAccounting` APK；不接入 MacroDroid；不做自研 Android 采集端、不做后端推送通知、不做后端渲染通知按钮。
- 不 Root、不使用 Xposed 模式；LSPatch 仅在实测漏抓偏多时作为后续备选评估，不进入 V3.0 实施范围。
- 不支持外币（非 CNY 记录在同步时跳过并计数）；不做资产管理/报销/债务子账本/多用户/多账本；不做拆单；不接大模型。
- 不做异机容灾备份、双机高可用、跨区域容灾；只保留基础 SQLite 存储与按需导出接口。
- 不做手机端动态读取后端自定义分类或后端规则；手机端悬浮窗仅服务 `AutoAccounting` 本地账本。

### 1.4 术语表

| 术语 | 含义 | 说明 / 禁用别名 |
| --- | --- | --- |
| `biz_date` | 业务日期 `(pay_time − 4h).date()`，`Asia/Shanghai` | 统一替代原 `meal_date`；所有统计/预算/对账/周期任务唯一日期口径 |
| `pay_time` | 支付发生时间，ISO 8601 带 `+08:00` 偏移 | 如 `2026-12-27T08:15:00+08:00` |
| 备份包（backup `.pk`） | `AutoAccounting` 通过 WebDAV 上传的压缩包，含 `auto.db`、`auto.index`、`settings.xml` | 只读解析，绝不回写 |
| 同步（sync） | 后端拉取/接收备份包并解析入库的过程 | 包括 scheduled / manual / upload 三种触发 |
| 确认浮层（confirm overlay） | `AutoAccounting` 自带的记账小面板（`FloatingTip`）与编辑对话框（`BillEditorDialog`） | 默认关闭逐笔确认；**本系统采用静默配置，不出现确认浮层**（见 §3.2 第 4 条）；不是后端通知、不是 Android 通知按钮 |
| 入库即写 | 账单一旦被采集/同步即写入，不等待人工确认 | 人工动作都是**后验修正** |
| 规则引擎 | 后端 `rules.yaml` 驱动的 `tx_type` 判定 + L0/L1/L2/L3 分类 | 不包含手机端 AutoRule JS |
| `possible_duplicate_of` | 疑似重复标记（指向更早的一笔） | **只标记不丢弃**；与「幂等去重」区分 |
| `external_txn_id` | 交易单号（微信/支付宝/银行/CSV 中可提取的唯一单号） | 有则用于幂等去重 |
| `invest` | 生产性投入（`ai_infra` 分类的 `cost_type`） | 不等于理财投资 |
| 冲抵归因 | `split_in` / `refund` 冲减哪一分类与 `cost_type` 的规则 | 见 §5.2 |

---

## 2. 总体架构与边界

### 2.1 架构图

```
┌──────────────────────── 小米手机（HyperOS，免 Root） ────────────────────────┐
│ AutoAccounting 4.0.1（OCR 模式）                                              │
│  通知/短信/无障碍/OCR 抓取 → 本地规则 → Room 本地库（auto.db）               │
│  开启「全自动记账」静默入账（不弹窗；修正统一在 PWA）                      │
│  WebDAV 自动备份（节流，界面触发）→ <webdav_url>/AutoAccounting/backup_*.pk     │
└───────────────────────────────────────────────────────────────────────────────┘
                                   │ HTTPS WebDAV（只读拉取）
                                   ▼
┌──────────────────────── 服务端（Ubuntu 2C2G，TZ=Asia/Shanghai） ──────────────┐
│ FastAPI（uvicorn --workers 1）+ APScheduler                                  │
│  ① 每日 04:10 拉取最新 .pk（或 POST /sync/webdav 手动 / POST /sync/upload）   │
│  ② 解压 → 校验 auto.index(version=202) → 只读打开 auto.db                     │
│  ③ 读取 BillInfoModel → 标准化 → 脱敏 → 幂等 upsert → 规则引擎                 │
│  ④ SQLite（WAL）：bills / categories / budgets / recurring_rules / ...        │
│  ⑤ 同步状态与告警（仅邮件 / PWA 横幅提示）                                      │
└───────────────────────────────────────────────────────────────────────────────┘
                                   │ 同源 HTTPS，Session Cookie / X-API-Key
                                   ▼
┌──────────────────────── 展示端：Vue 3 PWA（同源静态部署） ─────────────────────┐
│ 首页 4 卡 · 流水/餐次折叠 · 记一笔 · 周度抽检 · 分类管理 · 预算/设置 · CSV 对账 · 导出 │
└───────────────────────────────────────────────────────────────────────────────┘
```

### 2.2 职责边界（手机端 vs 后端）

| 能力 | 手机端 AutoAccounting | 后端 + PWA |
| --- | --- | --- |
| 抓取原始字段（金额、方向、时间、交易对方、原文等） | ✅ | — |
| 初始本地记账与浮窗查看/快捷修正 | ✅（仅作用于本地账本；推荐配置为静默入账，不弹窗） | — |
| WebDAV 自动备份 | ✅（内置） | — |
| 拉取、解析、标准化、脱敏、去重 | — | ✅ |
| `tx_type` 判定与分类（L0–L3） | ❌ 不要求、不读取 | ✅ 唯一权威 |
| 自定义分类、人工改账、删除/恢复、补录 | ❌ | ✅ |
| 最终统计、预算、周期账单、CSV 对账、导出 | ❌ | ✅ |

> **手机端修正不回流**：手机端悬浮窗/App 内对分类的修改（`cateName` 等）仅影响 `AutoAccounting` 本地账本；后端同步只读取原始字段并忽略其分类结果。任何影响本系统统计口径的修正，统一在 PWA 的流水微调 / 周度抽检中完成。

### 2.3 架构约束

- **无实时上报接口**：不提供 `POST /api/v1/ingest`；不依赖 Webhook。
- 同步延迟：正常为每日 04:10 拉取一次（可手动触发）；允许当天多次手动触发，幂等。
- 单实例部署：`uvicorn --workers 1`，APScheduler 与 Web 同进程；SQLite 开启 `WAL` 与 `busy_timeout=5000`。
- 时区固定 `Asia/Shanghai`，禁止依赖服务器默认时区。

### 2.4 数据与备份边界

- 主数据存 `backend/data/ledger.db`（SQLite）。
- **不构建异机容灾/防丢失体系**；不做每日自动快照保留策略（已取消 v2.2 的自动快照要求）。
- 保留 `GET /api/v1/export?format=csv|json` 供用户按需导出；用户自行保存导出文件。
- 服务器已完成 ICP 备案，不再列为部署前置条件；仍需配置域名与 HTTPS 证书自动续期。

---

## 3. 手机端采集与配置

### 3.1 工作模式与前置条件

| 工作模式 | 是否采用 | 前提 | 可覆盖范围 | 权限 / 配置 | 风险与说明 |
| --- | --- | --- | --- | --- | --- |
| **OCR（默认）** | ✅ 主力 | **不 Root**；`AutoAccounting 4.0.1` | 通知、短信、无障碍/OCR 页面识别 | 见 §3.2 | 稳定、免 Root；页面识别覆盖面取决于 App 场景，漏抓由月末 CSV 对账兜底 |
| **LSPatch** | ⚠️ 备选（仅评估） | 不 Root；用 LSPatch 生成补丁包安装（**不改源码**） | 微信/支付宝等 Hook 场景更全 | 补丁包需随宿主 App 升级重打；通知/悬浮窗/短信权限同 OCR | 若实测 OCR 漏抓偏多，再立项评估；不进入 V3.0 交付 |
| Xposed | ❌ 不使用 | Root + LSPosed | 最全 | — | 主力机不 Root，明确排除 |

### 3.2 默认 OCR 模式配置清单

1. **安装**：安装 `AutoAccounting 4.0.1`（Stable，备份包 `auto.index.version = 202`，包名 `net.ankio.auto`）。
2. **工作模式**：设为 **OCR 模式**；OCR 授权优先选 **Shizuku**（免 Root），不可用时选 **无障碍服务**。
3. **权限清单（逐项开启）**：
   - **悬浮窗权限 `SYSTEM_ALERT_WINDOW`**（非确认必需：推荐静默模式下不弹确认浮层；仅用于保存时 1px 透明保活浮窗 `SaveProgressView`，建议授予）。
   - **无障碍服务**（OCR 授权/页面读取）。
   - **通知使用权**（非 Xposed 下 `NotificationService` 生效；如微信/支付宝开启应用锁，关闭「隐藏通知内容」）。
   - **短信权限**（`RECEIVE_SMS` / `READ_SMS`，银行扣款短信）。
   - **通知权限 `POST_NOTIFICATIONS`**。
   - **后台弹出界面**、**自启动**；省电策略设为**无限制**；多任务界面**锁定**后台。
   - 如使用 Shizuku：为 AutoAccounting 授予 Shizuku 权限，并允许 Shizuku 自启动/后台常驻。
4. **记账设置（必须按本节改，不能保持默认）**：
   - 记账应用设为「仅自动记账」（不绑定钱迹/一木等第三方 App，避免重复）；`bookName = 默认账本`（同步仅读取该账本，可在后端 `source_book_name` 配置）。
   - **必须开启「全自动记账」**（`autoRecordBill = true`，界面文案「全自动记账 / 无需弹窗二次确认」）：抓取后直接保存，**每笔不再弹任何确认界面**。
   - **默认配置为什么不能用**：4.0.1 出厂默认 `autoRecordBill = false`、`floatTimeoutOff = 0`、`floatTimeoutAction = POP_EDIT_WINDOW`，代码逻辑（`BillWindowManager.processBill`）等价于**每笔抓取后直接弹出编辑对话框**；而对话框取消/点外部/返回会执行 `deleteBill()` 删除该笔本地账单（`confirmDeleteBill` 默认 `false`，无二次确认）。「长按操作」默认 `NO_ACCOUNT`（界面写「关闭」，实际也是删除账单）。保持默认会造成大量漏账，必须改。
   - 若坚持要逐笔看到耗时提示而非静默：可改为 `floatTimeoutOff > 0`（如 5 秒）+ `超时操作 = 自动记录`，并同步把「点击操作 / 长按操作」改为「编辑账单 / 自动记录」（不要保留「关闭」）；此模式每笔会显示倒计时小面板后自动入账。**本系统不采用该模式**，统一用上面的「全自动记账」静默入账 + PWA 周度抽检。
   - **静默模式的可见反馈**：保存期间 `SaveProgressView` 是 1px 全透明保活浮窗（不可见，仅需悬浮窗权限；创建失败只记日志、不阻断保存）。唯一可见反馈是一条**自动消失的 Toast**「自动记账成功，金额为 X」（由「自动记录账单时显示提醒」`showSuccessPopup` 控制，**默认开启**）；要求完全无提示时关闭该开关即可。无「已同步到服务器」提示——同步发生在之后的 WebDAV 备份与后端拉取。抓取未触发、保存失败均无界面提示（保存失败仅写日志），由 PWA 同步状态、周度抽检与月末对账兜底发现。
5. **WebDAV 自动备份**：
   - 在 AutoAccounting 设置中配置 WebDAV 地址、用户名、密码，并开启 **自动备份（auto_backup）**；
   - 上传目录固定为 `<webdav_url>/AutoAccounting`，文件命名 `backup_<versionName>(202)_<毫秒时间戳>.pk`；
   - 保留数量建议 ≥ 3（后端只取时间戳最新文件）。
6. **规则更新**：保持 AutoAccounting 自带规则更新即可；其本地分类结果不进入本系统规则。

### 3.3 已知局限与降级

- 自动备份仅在 **HomeActivity `onStop`（打开 App 后离开/退到后台）** 时尝试触发，并受 5 分钟节流（5 分钟内最多一次）；后端每日拉取的是 WebDAV 上**最新**备份包，若没有新备份则重复处理旧包（幂等，新增 0 笔；见 §4.1）。因此 **建议每天至少打开一次 AutoAccounting 并退出到后台** 以触发自动备份；否则新采集账单会滞留在手机本地，直到下次打开并离开 App 完成备份后才被后端拉取。
- 手机端确认交互由 AutoAccounting 的记账设置控制，与同步方式（路线 A/B）无关，**弹窗与否只看配置，不看是否打开过 App**。本系统统一采用静默配置（§3.2 第 4 条：开启「全自动记账」）：抓取即写入本地库，**每笔都不弹确认窗**；既没有逐笔浮层，也没有倒计时等待。手机端也不承担逐笔分类确认，低置信度/兜底账单统一由 PWA 周度抽检处理（§4.6）。若未开启「全自动记账」，4.0.1 默认会对每笔弹编辑对话框（取消=删除该笔），属于错误配置。
- 月末 CSV 对账为**可选**兜底，不强制；用户可在月内任意时间多次导出/上传，互不影响。

---

## 4. 同步、去重、判定与业务流程

### 4.1 备份同步流程（WebDAV）

**触发方式**：`scheduled`（每日 04:10，`Asia/Shanghai`）、`manual`（`POST /api/v1/sync/webdav`）、`upload`（`POST /api/v1/sync/upload`，手工上传 `.pk` 备份包）。

1.  **取包**：
    - scheduled/manual：读取 `settings` 中 WebDAV 配置，以 HTTP Basic Auth（与 AutoAccounting 的 WebDAV 配置一致）向 `<webdav_url>/AutoAccounting/` 发 `PROPFIND`（Depth: 1）列出 `.pk` 文件，按文件名时间戳取最新；无配置或连接失败记 `failed`。
    - upload：直接使用上传的 `.pk`（仅接受 zip 结构，校验 `auto.index`）。
2.  **校验**：计算压缩包 SHA-256；解压到临时目录；要求存在 `auto.db` 与 `auto.index`；解析 `auto.index`，要求 `version == 202` 且 `packageName == "net.ankio.auto"`；否则 `failed`（`error_message` 记 `UNSUPPORTED_BACKUP`）。
3.  **只读解析**：以 SQLite 只读方式打开 `auto.db`，读取 `BillInfoModel` 表（按 `id ASC`）；映射规则见 §12.2。
4.  **过滤**：
    - `bookName != source_book_name`（默认 `默认账本`）→ 计入 `skipped_other_book`。
    - `currency` 为空/缺失时按 `CNY` 处理；兼容纯字符串 `CNY` 与 JSON `{"code":"CNY",...}`；解析出的币种代码非 `CNY` → 计入 `skipped_non_cny` 并跳过。
    - `state = 'Wait2Edit'`（等待人工确认的账单，枚举名以字符串存储）→ 跳过并计入 `skipped`（防止“弹了窗但被取消/删除”的账单被计入；默认静默配置下全部为 `Edited`，不会命中）；`Synced` / `Edited` 正常入库。
    - 字段缺失/金额 ≤ 0/时间非法 → 计入 `skipped_invalid`，不中断整包。
5.  **标准化与脱敏**：`amount_cents = round(abs(money) × 100)`；`pay_time` 由毫秒时间戳转 `+08:00` ISO 8601；`biz_date = (pay_time − 4h).date()`；`raw_text` 按 §12.2 拼接并执行脱敏（验证码、完整卡号），长度截断 4096 字符。
6.  **幂等 upsert**（按 `(channel, source_bill_id)` 唯一键；`source_bill_id = BillInfoModel.id`）：
    - **不存在** → 执行去重与规则引擎，`INSERT`，事件 `sync_insert`。
    - **已存在且 `deleted_at IS NOT NULL`** → 跳过（尊重用户删除），计入 `skipped`。
    - **已存在** → 更新来源字段 `pay_time, biz_date, amount_cents, direction, raw_payee, raw_text, account_from, account_to, external_txn_id, currency`；若 `is_manual_locked = 0`，重新执行 `tx_type` 判定与分类并覆盖 `tx_type, category_code, sub_tag, rule_source, is_low_confidence, suggested_related_bill_id`，事件 `sync_update`；若 `is_manual_locked = 1`，保留人工分类字段只更新来源字段；字段无变化则计入 `skipped`。
    - **CSV 补录后被同步回补**：按 `(channel, source_bill_id)` 不存在、但存在唯一一条未删除且 `source_bill_id IS NULL` 的 `source_type='csv_diff'` 账单，且 `channel`、`biz_date`、`amount_cents`、`direction` 全部相同 → 不新增，将本次 `source_bill_id` 绑定到该账单（保留其 `source_ref` 与 `source_type='csv_diff'`），事件 `sync_update`，计入 `updated`；若存在多条候选，改为正常插入并将 `possible_duplicate_of` 指向最早一条候选（仍不丢弃）。
    - 不因来源包中缺少某条旧记录而删除本系统记录（同步**只增改不删**）。
7.  **记账与状态**：写 `sync_runs`（每次触发一条）并更新 `sync_state`（`last_success_at` 在 `success`/`partial` 时刷新；`consecutive_failures` 仅在 `failed` 时 +1，成功清零）；清理临时目录。
8.  **结果状态**：
    - `success`：文件拉取、校验、解析完成，且 `skipped_invalid = 0`；
    - `partial`：文件有效但存在行级无效被跳过（`skipped_invalid > 0`）；
    - `failed`：配置缺失、网络/WebDAV 错误、解压校验失败、数据库写入失败等致命错误（`error_message` 记录原因）。
    - 拉取到同一文件或新增 0 笔仍记 `success`。

### 4.2 去重规则

| 层级 | 规则 | 处理 |
| --- | --- | --- |
| 同步幂等 | `(channel, source_bill_id)` 唯一 | 已存在则更新/跳过，不重复插入 |
| 交易单号幂等 | `external_txn_id` 非空且已存在（唯一部分索引） | 不插入，计入 `skipped` |
| CSV 补录幂等 | `source_ref` 非空且已存在（唯一部分索引） | 不插入，`batch_import` 返回 `skipped_duplicates` |
| 疑似重复标记 | 无 `external_txn_id` 时：同 `channel`、同 `direction`、同 `amount_cents`，且 `abs(pay_time − 已有账单 pay_time) ≤ dedup_window_seconds`（默认 10 秒，可配置） | **仍插入**，置 `possible_duplicate_of = 更早一笔的 bill.id`；不丢弃任何一笔 |

> 连续两笔同价消费（如连买两瓶水）必须全部保留：仅靠 `possible_duplicate_of` 提示，由周度抽检/人工判断是否真的是重复。

### 4.3 `tx_type` 判定与分类顺序（后端唯一权威）

对每笔新建/来源字段变更且未锁定的账单，严格按以下顺序执行：

**Step 1：方向与结构提示（同步来源）**

同步解析 `BillInfoModel.type` 得到基础方向与结构化提示（见 §12.2）；`Expend/ExpendReimbursement → expense`、`ExpendLending → lend`、`ExpendRepayment/Transfer → transfer`、`IncomeRefund → refund`、`IncomeReimbursement → split_in`、`IncomeRepayment → repay`、`IncomeLending → transfer（借入，暂不计收支）`；`Income` 与方向未知的 `Transfer` 不作强结论，交给 Step 2/3。手工新建/CSV 补录以请求字段和规则引擎为准。

**Step 2：`tx_type_rules` 关键词/对象匹配**（`rules.yaml`，按 `priority` 升序，命中即停）

- 例：`退款 / 退回 / 退货退款`（in）→ `refund`；`工资 / 薪资 / 奖金 / 兼职 / 生活费`（in）→ `income`；`AA / 回款 / 报销 / 分摊 / 垫付回款`（in）→ `split_in`；`借出 / 垫付 / 代垫 / 借给`（out）→ `lend`；`还你 / 还我 / 归还借款`（in）→ `repay`；`花呗 / 信用卡 / 白条 / 还款 / 家用 / 给家里 / 零钱通 / 零钱提现`→ `transfer`；`同学代付 / 代付饭钱`→ `expense`（并写 `note="同学代付"`）。
- 规则可带 `direction`（`out`/`in`/`any`）；方向不符则跳过。

**Step 3：默认分支**

| 条件 | `tx_type` | 说明 |
| --- | --- | --- |
| `direction = out` 且无规则命中 | `expense` | 进入 Step 4 分类 |
| `direction = in` 且无规则命中，且近 48 小时内（`pay_time` 差值 ≤ 48h）存在候选 `expense` 账单 | `split_in` | `is_low_confidence = 1`；`suggested_related_bill_id` = 候选中最接近的一笔（条件：金额 ≥ 本笔金额，优先 `abs(金额差)` 最小，其次时间最近，且本笔金额 > 0） |
| `direction = in` 且无规则命中，且无候选 | `transfer` | 暂不计入收支的占位；`is_low_confidence = 1`，由周度抽检确认改为 `income`/`split_in`/`refund` 等 |

**代付语义（固定口径）**：

- **同学先垫付、我转钱给同学** → 我的转出记 `expense`，`note` 记 `同学代付`（按餐饮/时间规则正常分类）。
- **我先垫付、同学转回给我** → 商家消费记 `expense`；同学转回记 `split_in`，`related_bill_id` 指向那笔 `expense`（系统可在 48h 内给出候选提示；确认后回写）。

**Step 4：分类（仅 `tx_type = 'expense'` 执行）**

- 依次匹配 **L0 关键词规则 → L1 固定收款人映射 → L2 时间金额兜底 → L3 默认兜底**（详见 §6）；命中即停。
- 非 `expense` 的 `tx_type`（`split_in/refund/transfer/lend/repay/income`）不做消费分类，固定 `category_code = 'other'`、`sub_tag = ''` 作占位；它们不进入 `by_category` / `by_cost_type` / `net_expense`（`income` 单列）。

**`is_low_confidence = 1` 的情形汇总**：L3 默认兜底；入账方向为 `in` 且无匹配规则的 `split_in`/`transfer` 占位；同步中方向未知的 `Transfer` 提示；其余（L0/L1 命中、L2 时间兜底、规则命中的 `tx_type`、手工账）为 0。

### 4.4 「入库即写 + 后验修正」与悬浮窗

- 手机端按 §3.2 第 4 条开启「全自动记账」：抓取后由 `AutoAccounting` 直接保存到本地库（`state = Edited`），**不弹逐笔确认框、不依赖倒计时、不需要用户任何操作**；默认仅有一条自动消失的 Toast「自动记账成功，金额为 X」（可在手机端关闭）。无逐笔「已同步到服务器」提示：同步发生在之后 WebDAV 备份与后端拉取，期间手机端无任何提醒；保存失败仅写日志无提示。手机端本地分类结果不回流本系统（见 §2.2）。
- 若用户自行改回逐笔弹窗配置，那是手机端本地行为，不改变本系统口径：后端只解析最终落库的账单；未确认的 `Wait2Edit` 账单与已删除账单不进入统计（解析时跳过 `state = Wait2Edit`，见 §4.1 字段映射）。
- 人工修正统一在 PWA：流水微调 / 周度抽检 / 手工新建 / 删除恢复；任何分类类修改默认置 `is_manual_locked = 1` 并记录 `bill_events`（事件 `manual_patch` / `review_update`）。
- 抽检确认（`PATCH {"reviewed": true}`）只回写 `reviewed_at`，**不置锁、不改分类**；如同时修改分类字段则按人工修改处理并置锁。

### 4.5 月末 CSV 差异对账（可选、可多次）

- **可选触发**：不强制月末对账；未上传 CSV 时默认现有同步数据准确。月内可随时提前导出、上传、核对，**不限次数，互不影响**；每次上传生成独立 `reconcile_runs` 记录。
- **不限文件大小**：后端不设文件大小上限；Nginx 对 `/api/v1/reconcile/csv` 关闭 `client_max_body_size` 限制；后端流式写临时文件后解析。
- **解析**：识别微信/支付宝账单 CSV（字段映射见 §12.1），编码自动探测（UTF-8 BOM / UTF-8 / GBK），跳过表头前说明行、表尾汇总行；`收/支 = 不计收支` 的行跳过并计入 `ignored_rows`；日期时间转 `+08:00` 后计算 `biz_date`；金额字符串转分。
- **比较范围**：数据库侧仅取 `deleted_at IS NULL`、`channel IN (本次识别渠道, 'csv')`、`tx_type IN ('expense','split_in','refund','income')` 且 `biz_date` 落在 CSV 有效行日期区间内的记录；`transfer/lend/repay` 不参与（对应 CSV「不计收支」已跳过），`manual` 及其它渠道不参与并在结果说明区提示数量。
- **Diff 算法（多重集计数）**：按 `(biz_date, amount_cents, direction)` 分组计数；CSV 有效值计数 − 库内计数 > 0 → 输出为「疑似漏记」`missing[]`（按 CSV 行顺序取足数）；库内计数 − CSV 计数 > 0 → 输出「疑似多记」`extra_in_db[]`。
- **补录**：用户在 PWA 勾选 `missing[]` 的行，调用 `batch_import`（只传 `reconcile_id` + `source_refs`）；后端从该次 `reconcile_runs.missing_payload_json` 取回对应行，按规则引擎判定 `tx_type`/分类，`source_type = 'csv_diff'`、`rule_source = 'import'`（若用户显式传入分类则 `is_manual_locked = 1`），并通过 `source_ref` 幂等防重（算法：`csv:` + sha256(`channel|biz_date|amount_cents|direction|normalized_payee|external_txn_id|occurrence_index`)，`occurrence_index` 为同一文件内同键行序号，保证重复导出/重复上传仍命中同一 `source_ref`）。
- 结果仅展示差异，不自动修改任何已有账单。

### 4.6 周度抽检

- **抽检谓词**：`review_only=true` ⇔ `deleted_at IS NULL AND (rule_source IN ('time_guess','default') OR is_low_confidence = 1) AND reviewed_at IS NULL`。
- PWA 每周一在首页/抽检入口显示待抽检数量；不强制清空。
- 操作：
  - **确认无误**：`PATCH /api/v1/bills/{id}` 请求 `{"reviewed": true}` → 写 `reviewed_at = now`，不置锁；事件 `review_update`。
  - **修改分类/类型/关联**：`PATCH` 业务字段 + `reviewed: true` → 置 `is_manual_locked = 1` 并写 `reviewed_at`；事件 `review_update`。
  - **标记为重复**：`PATCH {"possible_duplicate_of": <bill_id>, "reviewed": true}` 只记录重复关系，**不会自动把该账单从统计中排除**；若确认属于误入账，再调用 `DELETE /api/v1/bills/{id}` 软删除（软删后不再计入统计/列表/对账）。PWA 抽检页「标记重复」按钮按「先 PATCH 标记，成功后 DELETE」两步执行。
  - 说明：`possible_duplicate_of` 字段本身仅作标记（自动去重也只用它提示），任何统计公式不读取它；只有 `deleted_at` 非空才会排除账单。
- 抽检列表字段：待抽检账单 + 候选关联账单（`suggested_related_bill_id` 及近 48h 候选）。

### 4.7 周期账单（Cron 兜底）

- **规则定义**：按月执行；`day_of_month ∈ [1,31]` 或 `-1`（月末）；`next_run_at` 为到期日 `04:05:00+08:00`。
  - 目标日计算：`day_of_month = -1` 或当月无该日（如 31 日在 30 天月）→ 取当月最后一天；否则取 `day_of_month`。
  - 创建时：若本月目标日 04:05 晚于当前时间，`next_run_at` 为本次；否则为下月目标日 04:05。
- **触发**：APScheduler 每日 04:05（Asia/Shanghai）扫描 `is_active = 1 AND next_run_at <= now` 的规则。
- **执行**：
  1. `next_run_at` 早于当前时间超过 24h（服务停机错过）→ **不追溯历史**，直接滚动到下一个未来触发时间，`last_run_status = 'skipped_missed'`，不生成账单。
  2. **防双计**：若存在 `deleted_at IS NULL`、`tx_type = 'expense'`、`category_code` 相同、`direction` 相同、`biz_date` 在 `[到期日 − 1 天, 到期日 + 1 天]` 且 `|amount_cents − 规则金额| ≤ max(100 分, 规则金额 × 1%)` 的账单 → 视为已被通知/同步采集，跳过入账，`last_run_status = 'skipped_duplicate'`，仅推进 `next_run_at`。
  3. 否则写入账单：`channel='recurring'`、`source_type='recurring'`、`rule_source='recurring'`、`is_low_confidence=0`、`is_manual_locked=0`、`pay_time=到期日 04:05:00+08:00`、`biz_date=到期日`、`category_code` 取规则值、`note` 为规则名（若 `note` 非空优先规则 note）、`recurring_rule_id=规则 id`、`tx_type=规则值`、`direction=规则值`；`last_run_status='booked'`；`next_run_at` 推进到下一月。
  4. 单条规则更新使用事务条件 `UPDATE recurring_rules SET next_run_at = ?, last_run_at = ?, last_run_status = ? WHERE id = ? AND next_run_at = ?` 防重复触发。
- 金额/日期变更：`PATCH` 修改 `day_of_month` 时重算 `next_run_at`（按上述规则）；修改金额/分类不回溯已生成账单；删除规则为物理删除，历史账单保留且 `recurring_rule_id` 置 NULL。

### 4.8 预算与观察模式生命周期

- 首次初始化（系统中从未存在任何月份预算）：通过 `PUT /api/v1/budgets/{month}` 首次创建且请求未显式给 `observation_mode` 时，应用层置 `observation_mode = 1`。
- 次月 1 日 04:00（Asia/Shanghai）定时任务：将所有 `month < 当前 biz 月` 且 `observation_mode = 1` 的月份置 `0`；新月份行一律 `observation_mode = 0`。
- 用户可随时在 PWA / API 手动切换 `observation_mode`。
- 新月份默认沿用上月额度：当某月无 `budgets` 行时，读取/统计会幂等继承最近一个更早月份的 `total_elastic_limit_cents` 创建当月行（`observation_mode = 0`）；若之前从未有任何预算 → 无预算（`has_budget = false`），PWA 隐藏安全线与预算进度并提示设置。
- 观察模式展示约束：`observation_mode = true` 时，`budget_status.today_safety_line_cents = null`、`warning_level = "normal"`；PWA 卡片① 只显示「今日已花」，不出现红色超支警示（其余数值可用中性色展示）。

### 4.9 同步状态与告警（仅邮件）

- 后端每次成功拉取备份包时，从文件名（`backup_*_(\d{13})\.pk`）解析备份包生成时间并写入 `sync_state.last_backup_at`。
- 每小时检查一次，满足以下任一条件即 `alert_active = true`，`alert_reasons` 列出全部命中原因：
  - `consecutive_failures >= 2`（连续 2 次定时同步失败）→ `sync_failed_consecutive`；
  - `last_success_at` 非空且 `now − last_success_at > alert_threshold_hours`（默认 40 小时，可在 36–48 范围内配置）→ `no_success_overdue`（服务端 / WebDAV / 凭据侧异常，即使按需同步也应尽快发现）；
  - **备份包过期**：`last_backup_at` 非空且 `now − last_backup_at > backup_stale_threshold_hours`（默认 168 小时 = 7 天，可在 24–720 范围内配置）→ `backup_file_stale`（WebDAV 上最新 `.pk` 长时间未更新，通常表示手机端很久没有打开并退出 AutoAccounting 触发自动备份；方案 A 按需同步下放宽到 7 天，避免每日催邮件）。
- **告警通道仅邮件**：配置 `SMTP_HOST`、`SMTP_PORT`、`SMTP_USER`、`SMTP_PASSWORD`、`ALERT_EMAIL_TO`（`SMTP_USE_TLS` 按邮箱服务商设置）时发送邮件至 `ALERT_EMAIL_TO`，邮件内容包含 `alert_reasons`、最后成功时间、最后备份包文件名与生成时间、连续失败次数、最后错误、PWA 地址。未配置 SMTP 时只写日志并在 `/api/v1/sync/status` 标记 `alert_active = true`、PWA 显示红色「同步异常/备份未更新」横幅；**不实现其它通知渠道**（无微信/Webhook/短信/推送）。
- 告警去重：同一 `alert_reasons` 状态每 24 小时最多发送一封邮件；状态恢复（`alert_active = false`）时不发送恢复邮件，仅日志与 PWA 横幅恢复。

---

## 5. 统计口径与业务规则

### 5.1 日期与业务日

- **统一规则**：`biz_date = (pay_time 的 Asia/Shanghai 本地时间 − 4 小时).date()`。`pay_time` 带 `+08:00` 偏移；`00:00–03:59` 发生的交易归属前一天。
- **唯一口径**：`bills.biz_date` 由后端从 `pay_time` 推导并写入；**不接受客户端直接指定**（`POST /bills` 传 `pay_time`，服务端推导；如需指定历史日期，传对应历史 `pay_time`）。
- **全链路一致**：月度统计、今日安全线、CSV 对账日期换算、周期账单 `biz_date`、预算月份、`raw_text` 清理均只使用 `biz_date`。
- 接口中 `month=YYYY-MM` 一律按 `biz_date LIKE 'YYYY-MM%'` 过滤。

### 5.2 `tx_type` 与净支出口径

| `tx_type` | 方向允许值（表级 CHECK） | 计入支出 | 计算 | 分类字段 |
| --- | --- | --- | --- | --- |
| `expense` | `out` | ✅ | `+amount_cents` | 正常按 L0–L3 分类 |
| `split_in` | `in` | ✅（冲减） | `−amount_cents`（冲抵归因分类） | `other` 占位（归因见下） |
| `refund` | `in` | ✅（冲减） | `−amount_cents`（冲抵归因分类） | `other` 占位（归因见下） |
| `transfer` | `out` / `in` | ❌ | 不计入 | `other` 占位 |
| `lend` | `out` | ❌ | 不计入（债权不计） | `other` 占位 |
| `repay` | `in` | ❌ | 不计入 | `other` 占位 |
| `income` | `in` | ❌（单列 `income_cents`） | `+income` | `other` 占位 |

**核心公式（当月，按 `biz_date`）**：

- `net_expense_cents = SUM(expense.amount) − SUM(split_in.amount) − SUM(refund.amount)`（仅 `deleted_at IS NULL`）。
- **冲抵归因规则**（决定 `split_in` / `refund` 落入哪个 `category_code` 与 `cost_type`）：
  1. 若 `related_bill_id` 非空且指向的账单满足「属于同一账本、非删除、`tx_type = 'expense'`」→ 按原单的 `category_code` 归因；
  2. 否则按冲抵单自身的 `category_code` 归因（通常为 `other`，属 `elastic`）。
  - 冲抵单的 `biz_date` **始终为自身发生月**：跨月退款不回改上月，直接冲抵退款发生月（例：11 月消费、12 月退款 → 冲减 12 月净支出与原单分类）。
- `by_cost_type[c] = Σ_{tx_type∈(expense,split_in,refund)} 符号 × amount`（按归因分类的 `cost_type` 分组），`c ∈ {rigid, elastic, invest}`。
- 恒等式（由 `category_code NOT NULL` 与所有分类均有 `cost_type` 保证）：
  `net_expense_cents == rigid + elastic + invest == Σ by_category[].net_expense_cents`。
- `by_category[]`：仅列 `tx_type ∈ (expense, split_in, refund)` 的归因结果，字段 `{category_code, name, cost_type, net_expense_cents, count}`；`count` 为该归因分类下的计入笔数（含冲抵单）。
- `income_cents = SUM(income.amount)`（单列，不参与净支出）。

### 5.3 分类字典与 `cost_type`

| `code` | 名称 | `cost_type` | `sub_tag` 取值 | 说明 |
| --- | --- | --- | --- | --- |
| `meal` | 正餐饮食 | `rigid` | `breakfast` / `lunch` / `dinner` / `''` | 食堂、普通外卖、同学代付饭钱；L0 命中时按 §6.4 时段补 `sub_tag`，午晚餐外时段为 `''` |
| `housing` | 居住固定 | `rigid` | `''` | 房租、水电网、话费、必要基础会员 |
| `transport` | 交通出行 | `rigid` | `''` | 地铁公交、通勤打车、火车票、骑行 |
| `medical` | 医疗健康 | `rigid` | `''` | 买药、看病、体检 |
| `ai_infra` | AI 与技术设施 | `invest` | `''` | 云服务器、域名、API Token 充值、AI 订阅、开发工具 |
| `snack` | 零食饮品 | `elastic` | `''` | 奶茶、咖啡、夜宵、零食 |
| `shopping` | 日用购物 | `elastic` | `''` | 超市、便利店、日用品、衣服、数码配件 |
| `social` | 娱乐社交 | `elastic` | `''` | 聚餐请客、娱乐、游戏、电影、运动、人情红包 |
| `learning` | 学习考试 | `elastic` | `''` | 书籍、课程、报名费 |
| `other` | 其他 / 待归类 | `elastic` | `''` | **系统兜底**：L3、非 expense 占位、未归因冲抵；不可停用/删除 |

- 支持用户在 PWA 新建自定义分类（`cost_type` 三选一，`code` 规则 `^[a-z][a-z0-9_]{1,31}$`，不传则自动生成 `custom_<序号>`；`name` 唯一）。系统分类不可改名/删除。
- 所有账单强制 `category_code NOT NULL`（见 §7）。

### 5.4 预算与安全线公式

对某月 `month`（通常为当前 `biz_date` 所在月）：

- `elastic_net_cents` = `by_cost_type.elastic`
- `scheduled_elastic_pending_cents` = 当前月时，对 `recurring_rules` 中 `is_active = 1 AND direction = 'out' AND tx_type = 'expense'` 且分类 `cost_type = 'elastic'` 的规则，取 `next_run_at` 的 `biz_date` 落在 `(today, 月末]` 的 `amount_cents` 之和；查询非当前月时为 `0`。
- `remaining_elastic_cents = max(0, total_elastic_limit_cents − elastic_net_cents − scheduled_elastic_pending_cents)`
- `remaining_days` = 查询月为当前月时，`今日（biz_date）到月末的天数（含今日）`；非当前月为 `0`。
- `today_safety_line_cents` = 当前月且 `remaining_days > 0` 且 `observation_mode = false` 时 `floor(remaining_elastic_cents / remaining_days)`，否则 `null`。
- `today_spent_cents` = 当前 `biz_date` 当日的 `expense − split_in − refund` 净额；查询月为当前月时有值，查询非当前月时为 `null`。此外接口顶层 `today` 对象**始终**返回服务器当前的 `biz_date` 与当日已花，不随查询 `month` 变化。
- `over_budget = (elastic_net_cents + scheduled_elastic_pending_cents) > total_elastic_limit_cents`（`has_budget = false` 时为 `false`）。
- `warning_level`：`observation_mode = true` 或无预算 → `normal`；`over_budget = true` → `over_budget`；否则若 `total_elastic_limit_cents > 0` 且 `remaining_elastic_cents <= 0.2 × total_elastic_limit_cents` → `near_limit`；其余 `normal`。
- 无预算（`has_budget = false`）：所有数值字段为 `null`，`remaining_days = 0`、`today_safety_line_cents = null`、`warning_level = "normal"`，PWA 隐藏安全线与预算进度。
- 上限不回补：若当月净退款使 `elastic_net_cents` 为负，剩余预算可高于额度（按公式 `max(0, ·)` 计算，不封顶）。

### 5.5 餐次聚合（展示层折叠）

- 仅对 `deleted_at IS NULL AND tx_type = 'expense' AND category_code = 'meal'` 的账单折叠（**仅折叠 `meal`**）。
- 折叠键：`(biz_date, category_code='meal', sub_tag)`；组内展示合计笔数、合计金额、明细 `items[]`（按 `pay_time` 倒序）。
- 折叠仅影响列表展示，不改变底层逐笔存储与统计口径（保留逐笔原子存储，不是数据库事务意义上的「原子」）。

---

## 6. 规则引擎与 `rules.yaml`

### 6.1 引擎阶段

1. **`tx_type_rules`**：按 `priority` 升序，同优先级规则按 `id` 字典序；命中即停（方向过滤 `direction: out|in|any`）。可输出 `tx_type`、可选 `note`。
2. 若最终 `tx_type != 'expense'` → `category_code='other'`、`sub_tag=''`，结束。
3. 若 `tx_type == 'expense'`：
   - **L0 关键词**（`l0_rules`）：按 `priority` 升序；同 `priority` 按命中关键词长度降序；每条规则 `exclude` 中任意词出现在匹配文本中则该规则不命中；命中即停；`rule_source='keyword'`。
   - **L1 固定收款人映射**（数据库 `payee_mappings`）：先匹配具体 `channel` 记录，再匹配 `channel=''` 的通用记录；按 `priority`、`id`；命中即停；`rule_source='payee_map'`。
   - **L2 时间金额兜底**（`l2_windows`）：仅对未命中 L0/L1 的 `expense`；按时间窗与金额区间匹配（24h 无缝）；命中即停；`rule_source='time_guess'`、`is_low_confidence=0`。
   - **L3 默认兜底**：`category_code='other'`、`sub_tag=''`、`rule_source='default'`、`is_low_confidence=1`。

**匹配文本** = `raw_payee + " " + raw_text`（去首尾空白）。关键词匹配为 Unicode 子串包含（大小写不敏感用于 ASCII，如 `Manner` 与 `manner`）。

### 6.2 L0 优先级与排除

- 示例优先级约定（数字越小越先）：`meal` 外卖/到店 10；`snack` 20；`medical` 20；`transport` 20；`ai_infra` 20；`housing` 20；`shopping` 30；`social` 25；`learning` 25。
- 所有关键词、`priority`、`exclude` 均在 `rules.yaml` 中可调；加载时校验：`priority` 为整数、`category` 必须为当前启用分类 code、正则/词法可解析。校验失败保留旧配置。
- `meal` 命中时按 §6.4 的 `meal_sub_tag_windows` 推导 `sub_tag`（`breakfast` / `lunch` / `dinner` / `''`）。

### 6.3 L2 全天候时间段（无缝覆盖 24 小时）

| 时间段（Asia/Shanghai） | 金额区间（分） | `category_code` | `sub_tag` |
| --- | --- | --- | --- |
| `04:00–05:59` | `100–2000` | `meal` | `breakfast` |
| `06:00–09:59` | `100–2000` | `meal` | `breakfast` |
| `10:00–14:29` | `800–4500` | `meal` | `lunch` |
| `14:30–16:59` | `500–3500` | `snack` | `''` |
| `17:00–21:29` | `800–5000` | `meal` | `dinner` |
| `21:30–03:59` | `500–3500` | `snack` | `''` |

- 时间按 `pay_time` 的本地时刻判断；`21:30–03:59` 中 `00:00–03:59` 的 `biz_date` 自然归属前一天。
- 金额不在区间 → L3；`L2` 对所有未命中 L0/L1 的 `expense` 生效（V3 不区分个人码/商户码，统一按「无关键词支付」兜底）。

### 6.4 正餐 `sub_tag` 时段

| `sub_tag` | 时段 |
| --- | --- |
| `breakfast` | `04:00–09:59` |
| `lunch` | `10:00–14:29` |
| `dinner` | `17:00–21:29` |
| `''` | 其余时段（`14:30–16:59`、`21:30–03:59`） |

### 6.5 `rules.yaml` 结构样例

> 文件位置：`backend/app/rules.yaml`；启动加载并 `watch` 文件变更自动热加载；校验失败保留旧配置并写错误日志，接口线程不中断。完整关键词可在不改代码前提下增补。

```yaml
version: 3
meta:
  updated_at: "2026-12-27"
  description: "server-side classification rules; hot-reload on change"

# 交易类型规则：priority 升序，命中即停；direction: out | in | any
tx_type_rules:
  - id: tx_refund
    priority: 5
    direction: in
    keywords: [退款, 退回, 退货退款, 退款成功]
    tx_type: refund
  - id: tx_income_salary
    priority: 10
    direction: in
    keywords: [工资, 薪资, 奖金, 绩效, 兼职, 生活费]
    tx_type: income
  - id: tx_split_in
    priority: 15
    direction: in
    keywords: [AA, 回款, 报销, 分摊, 垫付回款, 收款]
    tx_type: split_in
  - id: tx_repay
    priority: 18
    direction: in
    keywords: [还你, 还我, 归还借款, 还款给我]
    tx_type: repay
  - id: tx_lend
    priority: 20
    direction: out
    keywords: [借出, 借给, 垫付, 代垫]
    tx_type: lend
  - id: tx_classmate_daifu
    priority: 22
    direction: out
    keywords: [同学代付, 代付饭钱]
    tx_type: expense
    note: "同学代付"
  - id: tx_transfer
    priority: 25
    direction: any
    keywords: [花呗, 信用卡, 白条, 还款, 家用, 给家里, 零钱通, 零钱提现, 提现]
    tx_type: transfer

# L0 强特征关键词：priority 升序；同 priority 按命中关键词长度降序；exclude 任一命中则跳过该条
l0_rules:
  - id: l0_meal_meituan
    priority: 10
    category: meal
    keywords: [美团外卖, 到店餐饮, 外卖, 美食, 套餐, 食堂, 餐厅, 饭店, 快餐, 肯德基, 麦当劳, 汉堡, 披萨, 兰州拉面, 沙县小吃]
    exclude: [奶茶, 咖啡, 零食, 超市, 便利店]
  - id: l0_snack_coffee
    priority: 20
    category: snack
    keywords: [咖啡, 瑞幸, 库迪, 星巴克, Manner, 蜜雪冰城, 奶茶, 霸王茶姬, 喜茶, 奈雪, 古茗, 茶百道, 沪上阿姨, 零食, 夜宵]
    exclude: [咖啡机, 咖啡豆, 咖啡杯]
  - id: l0_medical
    priority: 20
    category: medical
    keywords: [药房, 药店, 医院, 诊所, 体检, 挂号, 买药]
    exclude: []
  - id: l0_transport
    priority: 20
    category: transport
    keywords: [滴滴, 高德打车, 地铁, 公交, 12306, 哈啰, 美团骑行, 青桔, 铁路, 火车票, 机票]
    exclude: []
  - id: l0_ai_infra
    priority: 20
    category: ai_infra
    keywords: [阿里云, 腾讯云, OpenAI, DeepSeek, Anthropic, Claude, Cloudflare, GitHub, SiliconFlow, 通义, 智谱, API充值, 域名, 服务器]
    exclude: []
  - id: l0_housing
    priority: 20
    category: housing
    keywords: [房租, 租金, 房东, 水费, 电费, 燃气费, 物业费, 宽带, 话费, 流量充值]
    exclude: []
  - id: l0_social
    priority: 25
    category: social
    keywords: [猫眼, 电影票, 电影, KTV, 足疗, 门票, 景区, 剧本杀, 酒店, 游戏, Steam, 请客, 红包]
    exclude: []
  - id: l0_learning
    priority: 25
    category: learning
    keywords: [书籍, 图书, 课程, 网课, 报名费, 考试费, 教材, 网课会员]
    exclude: []
  - id: l0_shopping
    priority: 30
    category: shopping
    keywords: [便利店, 超市, 百货, 果蔬, 罗森, 全家, 711, 7-Eleven, 盒马, 永辉, 沃尔玛, 山姆, 日用品, 数码配件]
    exclude: []

# L1 由数据库表 payee_mappings 管理（见 DDL），此处仅作首次迁移种子参考，运行时加载器忽略此键、不自动写入
l1_defaults:
  - channel: ""
    raw_payee: "房东"
    alias: "房东"
    default_tx_type: expense
    default_category: housing
    sub_tag: ""
    priority: 10

# L2 全天候时间兜底（按顺序匹配，金额区间为分，含端点）
l2_windows:
  - id: l2_breakfast_early
    start: "04:00"
    end: "05:59"
    amount_min_cents: 100
    amount_max_cents: 2000
    category: meal
    sub_tag: breakfast
  - id: l2_breakfast
    start: "06:00"
    end: "09:59"
    amount_min_cents: 100
    amount_max_cents: 2000
    category: meal
    sub_tag: breakfast
  - id: l2_lunch
    start: "10:00"
    end: "14:29"
    amount_min_cents: 800
    amount_max_cents: 4500
    category: meal
    sub_tag: lunch
  - id: l2_afternoon_snack
    start: "14:30"
    end: "16:59"
    amount_min_cents: 500
    amount_max_cents: 3500
    category: snack
    sub_tag: ""
  - id: l2_dinner
    start: "17:00"
    end: "21:29"
    amount_min_cents: 800
    amount_max_cents: 5000
    category: meal
    sub_tag: dinner
  - id: l2_late_snack
    start: "21:30"
    end: "03:59"
    amount_min_cents: 500
    amount_max_cents: 3500
    category: snack
    sub_tag: ""

meal_sub_tag_windows:
  - sub_tag: breakfast
    start: "04:00"
    end: "09:59"
  - sub_tag: lunch
    start: "10:00"
    end: "14:29"
  - sub_tag: dinner
    start: "17:00"
    end: "21:29"

# L3 默认兜底
l3_default:
  category: other
  sub_tag: ""
  is_low_confidence: true
```

---

## 7. 数据模型（SQLite 完整 DDL）

### 7.1 连接级设置（必须每个连接执行）

以下 `PRAGMA` 不属于建表脚本，必须在 `db.py` 每次新建连接时执行：

```sql
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;
```

`PRAGMA journal_mode = WAL;` 在初始化数据库时执行一次（持久生效）。

### 7.2 完整 DDL（`migrations/001_init.sql`）

```sql
-- ============================================================
-- 个人无感自动记账系统 PRD v3.0 初始 schema
-- SQLite 3；日期时间均为带 +08:00 偏移的 ISO 8601 文本
-- ============================================================

CREATE TABLE IF NOT EXISTS schema_migrations (
    version     INTEGER PRIMARY KEY,
    applied_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS categories (
    code        TEXT PRIMARY KEY CHECK (length(code) BETWEEN 2 AND 32),
    name        TEXT NOT NULL UNIQUE,
    cost_type   TEXT NOT NULL CHECK (cost_type IN ('rigid', 'elastic', 'invest')),
    sort_order  INTEGER NOT NULL DEFAULT 100,
    is_active   INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    is_system   INTEGER NOT NULL DEFAULT 0 CHECK (is_system IN (0, 1)),
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

-- 周期账单规则（必须先于 bills 建表）
CREATE TABLE IF NOT EXISTS recurring_rules (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL,
    amount_cents    INTEGER NOT NULL CHECK (amount_cents > 0),
    direction       TEXT NOT NULL DEFAULT 'out' CHECK (direction IN ('out', 'in')),
    tx_type         TEXT NOT NULL DEFAULT 'expense'
                    CHECK (tx_type IN ('expense', 'split_in', 'refund', 'transfer', 'lend', 'repay', 'income')),
    category_code   TEXT NOT NULL REFERENCES categories(code),
    sub_tag         TEXT NOT NULL DEFAULT '' CHECK (sub_tag IN ('', 'breakfast', 'lunch', 'dinner')),
    day_of_month    INTEGER NOT NULL CHECK (day_of_month BETWEEN -1 AND 31 AND day_of_month <> 0),
    next_run_at     TEXT NOT NULL,          -- 到期日 04:05:00+08:00
    last_run_at     TEXT DEFAULT NULL,
    last_run_status TEXT DEFAULT NULL
                    CHECK (last_run_status IS NULL OR last_run_status IN ('booked', 'skipped_duplicate', 'skipped_missed')),
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    note            TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL,
    CHECK (
        (tx_type IN ('expense', 'lend') AND direction = 'out')
        OR (tx_type IN ('split_in', 'refund', 'income', 'repay') AND direction = 'in')
        OR (tx_type = 'transfer')
    )
);

CREATE TABLE IF NOT EXISTS bills (
    id                        INTEGER PRIMARY KEY AUTOINCREMENT,
    channel                   TEXT NOT NULL
                              CHECK (channel IN ('wechat', 'alipay', 'bank_sms', 'manual', 'recurring', 'csv', 'other')),
    source_type               TEXT NOT NULL
                              CHECK (source_type IN ('sync', 'recurring', 'csv_diff', 'manual')),
    direction                 TEXT NOT NULL CHECK (direction IN ('out', 'in')),
    tx_type                   TEXT NOT NULL
                              CHECK (tx_type IN ('expense', 'split_in', 'refund', 'transfer', 'lend', 'repay', 'income')),
    amount_cents              INTEGER NOT NULL CHECK (amount_cents > 0),
    currency                  TEXT NOT NULL DEFAULT 'CNY' CHECK (currency = 'CNY'),
    raw_payee                 TEXT NOT NULL DEFAULT '',
    raw_text                  TEXT NOT NULL DEFAULT '',
    category_code             TEXT NOT NULL REFERENCES categories(code),
    sub_tag                   TEXT NOT NULL DEFAULT '' CHECK (sub_tag IN ('', 'breakfast', 'lunch', 'dinner')),
    biz_date                  TEXT NOT NULL CHECK (biz_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    pay_time                  TEXT NOT NULL,                -- ISO 8601 +08:00
    account_from              TEXT DEFAULT NULL,
    account_to                TEXT DEFAULT NULL,
    note                      TEXT NOT NULL DEFAULT '',
    related_bill_id           INTEGER REFERENCES bills(id),
    suggested_related_bill_id INTEGER REFERENCES bills(id),
    possible_duplicate_of     INTEGER REFERENCES bills(id),
    rule_source               TEXT NOT NULL
                              CHECK (rule_source IN ('keyword', 'payee_map', 'time_guess', 'default', 'manual', 'recurring', 'import')),
    is_low_confidence         INTEGER NOT NULL DEFAULT 0 CHECK (is_low_confidence IN (0, 1)),
    is_manual_locked          INTEGER NOT NULL DEFAULT 0 CHECK (is_manual_locked IN (0, 1)),
    reviewed_at               TEXT DEFAULT NULL,
    source_bill_id            TEXT DEFAULT NULL,           -- AutoAccounting 账单 id
    external_txn_id           TEXT DEFAULT NULL,           -- 微信/支付宝/银行交易单号
    source_ref                TEXT DEFAULT NULL,           -- CSV 补录幂等键
    recurring_rule_id         INTEGER REFERENCES recurring_rules(id) ON DELETE SET NULL,
    deleted_at                TEXT DEFAULT NULL,
    created_at                TEXT NOT NULL,
    updated_at                TEXT NOT NULL,
    CHECK (
        (tx_type IN ('expense', 'lend') AND direction = 'out')
        OR (tx_type IN ('split_in', 'refund', 'income', 'repay') AND direction = 'in')
        OR (tx_type = 'transfer')
    ),
    CHECK (related_bill_id IS NULL OR related_bill_id <> id),
    CHECK (suggested_related_bill_id IS NULL OR suggested_related_bill_id <> id),
    CHECK (possible_duplicate_of IS NULL OR possible_duplicate_of <> id)
);

CREATE INDEX IF NOT EXISTS idx_bills_biz_date ON bills(biz_date);
CREATE INDEX IF NOT EXISTS idx_bills_fold ON bills(biz_date, category_code, sub_tag) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_bills_month_tx ON bills(biz_date, tx_type) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_bills_review ON bills(rule_source, is_low_confidence, reviewed_at) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_bills_channel_date ON bills(channel, biz_date) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_bills_related ON bills(related_bill_id);
CREATE INDEX IF NOT EXISTS idx_bills_suggested ON bills(suggested_related_bill_id);
CREATE INDEX IF NOT EXISTS idx_bills_recurring ON bills(recurring_rule_id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_bills_source_bill ON bills(channel, source_bill_id) WHERE source_bill_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ux_bills_external_txn ON bills(external_txn_id) WHERE external_txn_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ux_bills_source_ref ON bills(source_ref) WHERE source_ref IS NOT NULL;

CREATE TABLE IF NOT EXISTS bill_events (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    bill_id      INTEGER NOT NULL REFERENCES bills(id),
    event_type   TEXT NOT NULL CHECK (event_type IN (
                    'sync_insert', 'sync_update', 'manual_create', 'manual_patch',
                    'review_update', 'reclassify', 'csv_import', 'delete', 'restore'
                 )),
    actor        TEXT NOT NULL CHECK (actor IN ('system', 'user', 'scheduler')),
    before_json  TEXT DEFAULT NULL,
    after_json   TEXT DEFAULT NULL,
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bill_events_bill ON bill_events(bill_id, created_at);

CREATE TABLE IF NOT EXISTS budgets (
    month                      TEXT PRIMARY KEY CHECK (month GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'),
    total_elastic_limit_cents  INTEGER NOT NULL DEFAULT 0 CHECK (total_elastic_limit_cents >= 0),
    observation_mode           INTEGER NOT NULL DEFAULT 0 CHECK (observation_mode IN (0, 1)),
    created_at                 TEXT NOT NULL,
    updated_at                 TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS payee_mappings (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    channel           TEXT NOT NULL DEFAULT ''
                      CHECK (channel IN ('', 'wechat', 'alipay', 'bank_sms', 'manual', 'recurring', 'csv', 'other')),
    raw_payee         TEXT NOT NULL CHECK (length(trim(raw_payee)) > 0),
    alias             TEXT NOT NULL DEFAULT '',
    default_tx_type   TEXT NOT NULL DEFAULT 'expense'
                      CHECK (default_tx_type IN ('expense', 'split_in', 'refund', 'transfer', 'lend', 'repay', 'income')),
    default_category  TEXT NOT NULL REFERENCES categories(code),
    sub_tag           TEXT NOT NULL DEFAULT '' CHECK (sub_tag IN ('', 'breakfast', 'lunch', 'dinner')),
    priority          INTEGER NOT NULL DEFAULT 100,
    is_active         INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    UNIQUE (channel, raw_payee)
);
CREATE INDEX IF NOT EXISTS idx_payee_mappings_lookup ON payee_mappings(raw_payee, is_active, priority);

CREATE TABLE IF NOT EXISTS sync_runs (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    trigger_type       TEXT NOT NULL CHECK (trigger_type IN ('scheduled', 'manual', 'upload')),
    status             TEXT NOT NULL CHECK (status IN ('success', 'partial', 'failed')),
    backup_filename    TEXT DEFAULT NULL,
    backup_sha256      TEXT DEFAULT NULL,
    total_rows         INTEGER NOT NULL DEFAULT 0,
    inserted           INTEGER NOT NULL DEFAULT 0,
    updated            INTEGER NOT NULL DEFAULT 0,
    skipped            INTEGER NOT NULL DEFAULT 0,
    skipped_non_cny    INTEGER NOT NULL DEFAULT 0,
    skipped_other_book INTEGER NOT NULL DEFAULT 0,
    skipped_invalid    INTEGER NOT NULL DEFAULT 0,
    error_message      TEXT DEFAULT NULL,
    started_at         TEXT NOT NULL,
    finished_at        TEXT DEFAULT NULL
);
CREATE INDEX IF NOT EXISTS idx_sync_runs_started ON sync_runs(started_at);

CREATE TABLE IF NOT EXISTS sync_state (
    id                     INTEGER PRIMARY KEY CHECK (id = 1),
    last_success_at        TEXT DEFAULT NULL,
    last_attempt_at        TEXT DEFAULT NULL,
    last_status            TEXT DEFAULT NULL CHECK (last_status IS NULL OR last_status IN ('success', 'partial', 'failed')),
    last_error             TEXT DEFAULT NULL,
    consecutive_failures   INTEGER NOT NULL DEFAULT 0,
    last_backup_filename   TEXT DEFAULT NULL,
    last_backup_at         TEXT DEFAULT NULL,   -- 由备份文件名时间戳解析出的备份包生成时间
    last_backup_sha256     TEXT DEFAULT NULL,
    updated_at             TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reconcile_runs (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    channel              TEXT NOT NULL CHECK (channel IN ('wechat', 'alipay', 'csv', 'other')),
    filename             TEXT NOT NULL,
    file_sha256          TEXT NOT NULL,
    date_from            TEXT NOT NULL,
    date_to              TEXT NOT NULL,
    csv_rows             INTEGER NOT NULL,
    ignored_rows         INTEGER NOT NULL DEFAULT 0,
    db_rows              INTEGER NOT NULL,
    matched_rows         INTEGER NOT NULL,
    missing_count        INTEGER NOT NULL,
    extra_count          INTEGER NOT NULL,
    missing_payload_json TEXT NOT NULL,   -- JSON 数组：可补录的疑似漏记行
    created_at           TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reconcile_runs_created ON reconcile_runs(created_at);
```

### 7.3 种子数据

```sql
INSERT OR IGNORE INTO schema_migrations(version, applied_at)
VALUES (1, '2026-12-27T00:00:00+08:00');

INSERT OR IGNORE INTO categories (code, name, cost_type, sort_order, is_active, is_system, created_at, updated_at) VALUES
('meal',      '正餐饮食',     'rigid',   10, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00'),
('housing',   '居住固定',     'rigid',   20, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00'),
('transport', '交通出行',     'rigid',   30, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00'),
('medical',   '医疗健康',     'rigid',   40, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00'),
('ai_infra',  'AI 与技术设施', 'invest',  50, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00'),
('snack',     '零食饮品',     'elastic', 60, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00'),
('shopping',  '日用购物',     'elastic', 70, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00'),
('social',    '娱乐社交',     'elastic', 80, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00'),
('learning',  '学习考试',     'elastic', 90, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00'),
('other',     '其他/待归类',  'elastic', 99, 1, 1, '2026-12-27T00:00:00+08:00', '2026-12-27T00:00:00+08:00');

INSERT OR IGNORE INTO sync_state (id, updated_at)
VALUES (1, '2026-12-27T00:00:00+08:00');

INSERT OR IGNORE INTO settings (key, value, updated_at) VALUES
('source_book_name',       '默认账本', '2026-12-27T00:00:00+08:00'),
('sync_time',              '04:10',    '2026-12-27T00:00:00+08:00'),
('alert_threshold_hours',  '40',       '2026-12-27T00:00:00+08:00'),
('backup_stale_threshold_hours', '168', '2026-12-27T00:00:00+08:00'),
('raw_text_keep_days',     '90',       '2026-12-27T00:00:00+08:00'),
('dedup_window_seconds',   '10',       '2026-12-27T00:00:00+08:00'),
('aa_link_window_hours',   '48',       '2026-12-27T00:00:00+08:00');
```

### 7.4 数据约束与字段说明

- **金额**：全链路整数分；`amount_cents > 0`，方向由 `direction` / `tx_type` 表达，不存负数。
- **方向约束**：`bills` 与 `recurring_rules` 均有表级 CHECK：`expense/lend → out`、`split_in/refund/income/repay → in`、`transfer → out/in`。
- **关联约束**：`related_bill_id` 仅允许指向 `tx_type='expense'` 的未删除账单（应用层校验，DDL 只支持防自指）；`suggested_related_bill_id` 仅作提示，不参与统计；`possible_duplicate_of` 指向更早一笔。
- **非 expense 的分类固定为 `other`**：由应用层强制，保证 `category_code NOT NULL` 且分类统计过滤 `tx_type IN ('expense','split_in','refund')` 后三分法恒等于 `net_expense_cents`。
- **时间**：所有时间字段由应用层写入带 `+08:00` 的 ISO 8601；`biz_date` 只由服务端从 `pay_time` 推导。
- **审计**：创建账单写 `bill_events(sync_insert / manual_create / csv_import)`；更新写 `sync_update` / `manual_patch` / `review_update`；重算写 `reclassify`；删除/恢复写 `delete` / `restore`。
- **软删除**：`deleted_at` 非空即从列表/统计/对账/抽检中排除；`source_bill_id` / `source_ref` 唯一索引保留，重新同步/重复导入同一来源不会复活已删记录。
- **`raw_text` 保留期**：每日 04:00 清理任务将 `created_at` 早于 `raw_text_keep_days`（默认 90 天，0 表示永久保留）的账单的 `raw_text` 置为空串；`raw_payee` 不清理；清空后使用空字符串参与后续规则重算匹配。

### 7.5 迁移

- 所有 schema 变更以 `backend/app/migrations/00N_*.sql` 顺序执行，执行后在 `schema_migrations` 记录版本；启动时自动执行未应用的迁移。
- `PRAGMA foreign_keys = ON`、`PRAGMA busy_timeout = 5000` 在每个连接建立后执行；`journal_mode=WAL` 在初始化时执行一次。

---

## 8. 接口契约（FastAPI）

### 8.0 通用约定

**基础信息**

- Base Path：`/api/v1`（`/health` 除外）；所有请求/响应 `Content-Type: application/json; charset=utf-8`（文件上传除外）。
- 全链路金额为**整数分**；布尔字段在 JSON 中用 `true/false`（对应 DDL 的 0/1）；时间为带 `+08:00` 的 ISO 8601 字符串；`biz_date` 为 `YYYY-MM-DD`。
- 同源部署：PWA 与 API 同域；**CORS 仅同源**（不返回跨域 `Access-Control-Allow-Origin: *`）。

**认证**

| 方式 | 说明 |
| --- | --- |
| PWA 登录态 Cookie | `POST /api/v1/auth/login` 成功后下发 `ledger_session`（`HttpOnly; Secure; SameSite=Strict; Path=/`），有效期内访问全部 `/api/v1/*`；前端**不持有** API Key |
| `X-API-Key` 请求头 | 供 curl / 脚本调用；密钥来自环境变量 `API_KEY`（≥ 32 字节随机字符串），服务端常量时间比较 |
| 免认证 | `GET /health`、`POST /api/v1/auth/login` |

**统一错误响应**

```json
{ "code": "INVALID_REQUEST", "message": "amount_cents must be > 0" }
```

| HTTP | `code` | 含义 |
| --- | --- | --- |
| 400 | `INVALID_REQUEST` | 参数缺失/格式错误/业务校验失败（如方向与 tx_type 不合法、解锁与其他字段同传） |
| 401 | `UNAUTHENTICATED` | 未登录、Cookie 失效或 API Key 错误 |
| 403 | `FORBIDDEN` | 已认证但无权操作（如修改/删除系统分类） |
| 404 | `NOT_FOUND` | 资源不存在（账单/规则/分类/对账批次） |
| 409 | `CONFLICT` | 唯一冲突/状态冲突（如分类名重复、重复 source_ref 的非法操作） |
| 429 | `TOO_MANY_REQUESTS` | 触发限流 |
| 500 | `INTERNAL_ERROR` | 服务端异常（日志留 `request_id`，不返回堆栈） |

**接口总览**

| 分组 | 方法与路径 | 说明 |
| --- | --- | --- |
| Auth | `POST /api/v1/auth/login` / `POST /api/v1/auth/logout` / `GET /api/v1/auth/me` | 登录/登出/会话检查 |
| Health | `GET /health` | 仅返回 `{"status":"ok"}` |
| Sync | `POST /api/v1/sync/webdav` / `POST /api/v1/sync/upload` / `GET /api/v1/sync/status` | 手动拉取 WebDAV / 上传 `.pk` / 同步状态 |
| Settings | `GET /api/v1/settings/webdav` / `PUT /api/v1/settings/webdav` | WebDAV 与邮件告警配置 |
| Bills | `GET /api/v1/bills` / `GET /api/v1/bills/{id}` / `POST /api/v1/bills` / `PATCH /api/v1/bills/{id}` / `DELETE /api/v1/bills/{id}` / `POST /api/v1/bills/{id}/restore` | 查询/详情/新建/修改/软删/恢复 |
| Bills | `POST /api/v1/bills/batch_import` / `POST /api/v1/reclassify` | CSV 差异补录 / 一键重算 |
| Reconcile | `POST /api/v1/reconcile/csv` | 上传 CSV 做多重集 Diff（不限大小） |
| Stats | `GET /api/v1/stats/monthly` / `GET /api/v1/stats/rules` | 月度看板数据 / 规则命中分布 |
| Budgets | `GET /api/v1/budgets/{month}` / `PUT /api/v1/budgets/{month}` | 预算与观察模式 |
| Recurring | `GET /api/v1/recurring` / `POST /api/v1/recurring` / `PATCH /api/v1/recurring/{id}` / `DELETE /api/v1/recurring/{id}` | 周期账单 CRUD |
| Categories | `GET /api/v1/categories` / `POST /api/v1/categories` / `PATCH /api/v1/categories/{code}` / `DELETE /api/v1/categories/{code}` | 分类管理（含自定义分类） |
| Export | `GET /api/v1/export`（`format=csv` 或 `format=json`） | 数据导出 |

---

### 8.1 Auth

#### `POST /api/v1/auth/login`

请求：

```json
{ "password": "<APP_ACCESS_PASSWORD>" }
```

响应 `200`（同时 `Set-Cookie: ledger_session=...; HttpOnly; Secure; SameSite=Strict; Path=/`）：

```json
{ "ok": true, "expires_at": "2027-01-26T00:20:00+08:00" }
```

失败 `401`：

```json
{ "code": "UNAUTHENTICATED", "message": "invalid password" }
```

> 校验对象为环境变量 `APP_ACCESS_PASSWORD_HASH`（bcrypt/argon2 哈希）；会话使用 `SESSION_SECRET` 签名，默认 30 天有效；登录接口 Nginx 限流 5 次/分钟/IP。

#### `POST /api/v1/auth/logout`

响应 `200`（清除 Cookie）：

```json
{ "ok": true }
```

#### `GET /api/v1/auth/me`

响应 `200`（未登录时 401）：

```json
{ "authenticated": true, "auth_mode": "cookie", "expires_at": "2027-01-26T00:20:00+08:00" }
```

---

### 8.2 Health

#### `GET /health`（免认证）

响应 `200`，**只返回**：

```json
{ "status": "ok" }
```

---

### 8.3 同步与设置

#### `GET /api/v1/settings/webdav`

响应 `200`：

```json
{
  "webdav_url": "https://dav.example.com/dav",
  "webdav_username": "ledger",
  "webdav_password_set": true,
  "remote_dir": "AutoAccounting",
  "sync_time": "04:10",
  "alert_threshold_hours": 40,
  "backup_stale_threshold_hours": 168,
  "email_configured": true
}
```

#### `PUT /api/v1/settings/webdav`

请求（`webdav_password` 省略表示保持原值；`alert_threshold_hours` 必须在 36–48，`backup_stale_threshold_hours` 必须在 24–720；二者均省略时保持原值）：

```json
{
  "webdav_url": "https://dav.example.com/dav",
  "webdav_username": "ledger",
  "webdav_password": "app-password-or-webdav-password",
  "sync_time": "04:10",
  "alert_threshold_hours": 40,
  "backup_stale_threshold_hours": 168
}
```

响应 `200`：同 `GET` 结构（不回显密码）。校验失败 `400`（另一字段同类错误为 `backup_stale_threshold_hours must be between 24 and 720`）：

```json
{ "code": "INVALID_REQUEST", "message": "alert_threshold_hours must be between 36 and 48" }
```

> `webdav_password` 存于服务端 `settings` 表（仅服务端读取，不返回前端）；告警仅支持邮箱，`SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` / `SMTP_PASSWORD` / `SMTP_USE_TLS` / `ALERT_EMAIL_TO` 为环境变量，`email_configured` 反映 SMTP 相关变量是否齐全。

#### `GET /api/v1/sync/status`

响应 `200`（示例时刻约 05:22）：

```json
{
  "last_success_at": "2026-12-27T04:10:05+08:00",
  "last_attempt_at": "2026-12-27T04:10:05+08:00",
  "last_status": "success",
  "last_error": null,
  "consecutive_failures": 0,
  "last_backup_filename": "backup_4.0.1(202)_1798315680000.pk",
  "last_backup_at": "2026-12-27T04:08:00+08:00",
  "last_backup_sha256": "4d1c0a9e0c2d8f5a6b7c8d9e0f1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c",
  "hours_since_last_success": 1.2,
  "backup_file_age_hours": 1.23,
  "backup_stale": false,
  "alert_threshold_hours": 40,
  "backup_stale_threshold_hours": 168,
  "alert_active": false,
  "alert_reasons": []
}
```

> 字段说明：`last_backup_at` 由最新备份包文件名中的 13 位毫秒时间戳解析为 `+08:00` 时间；`backup_file_age_hours = now − last_backup_at`（从未拉取过为 `null`）；`backup_stale = (backup_file_age_hours > backup_stale_threshold_hours)`；`no_success_overdue` 仍按 `alert_threshold_hours` 判定；`alert_reasons` 可为 `["sync_failed_consecutive","no_success_overdue","backup_file_stale"]` 的任意子集。若从未成功过，`last_success_at`、`hours_since_last_success`、`last_backup_at`、`backup_file_age_hours` 为 `null`，`backup_stale=false`，`alert_active` 由同步失败/超时条件判定。

#### `POST /api/v1/sync/webdav`

无请求体。立即执行一次 WebDAV 拉取（`trigger_type='manual'`）。响应 `200`（同步执行完成后返回；失败仍返回 `200` 并携带 `status:"failed"`，便于前端展示）：

```json
{
  "sync_run_id": 88,
  "trigger_type": "manual",
  "status": "success",
  "backup_filename": "backup_4.0.1(202)_1798315680000.pk",
  "backup_sha256": "4d1c0a9e0c2d8f5a6b7c8d9e0f1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c",
  "total_rows": 231,
  "inserted": 2,
  "updated": 1,
  "skipped": 228,
  "skipped_non_cny": 0,
  "skipped_other_book": 0,
  "skipped_invalid": 0,
  "error_message": null,
  "started_at": "2026-12-27T09:10:00+08:00",
  "finished_at": "2026-12-27T09:10:02+08:00"
}
```

失败示例（仍为 `200`，注意与 HTTP 错误区分）：

```json
{
  "sync_run_id": 89,
  "trigger_type": "manual",
  "status": "failed",
  "backup_filename": null,
  "backup_sha256": null,
  "total_rows": 0,
  "inserted": 0,
  "updated": 0,
  "skipped": 0,
  "skipped_non_cny": 0,
  "skipped_other_book": 0,
  "skipped_invalid": 0,
  "error_message": "WEBDAV_UNAVAILABLE: HTTP 503",
  "started_at": "2026-12-27T09:11:00+08:00",
  "finished_at": "2026-12-27T09:11:05+08:00"
}
```

#### `POST /api/v1/sync/upload`

`multipart/form-data`：字段 `file`（必填，`.pk` 备份包，`trigger_type='upload'`）。

```
curl -X POST https://ledger.example.com/api/v1/sync/upload \
  -H "X-API-Key: $API_KEY" -F "file=@backup_4.0.1(202)_1798315680000.pk"
```

响应 `200`：与 `POST /sync/webdav` 相同结构（`trigger_type` 为 `"upload"`；`backup_filename` 为上传文件名）。非 zip/校验失败时 `status:"failed"`，`error_message` 为 `UNSUPPORTED_BACKUP: ...`。

---

### 8.4 账单（Bills）

**Bill 对象（所有返回账单的接口共用）**

```json
{
  "id": 1024,
  "channel": "wechat",
  "source_type": "sync",
  "direction": "out",
  "tx_type": "expense",
  "amount_cents": 1500,
  "currency": "CNY",
  "raw_payee": "瑞幸咖啡",
  "raw_text": "瑞幸咖啡 | 生椰拿铁",
  "category_code": "snack",
  "sub_tag": "",
  "biz_date": "2026-12-27",
  "pay_time": "2026-12-27T08:15:00+08:00",
  "account_from": "微信零钱",
  "account_to": null,
  "note": "",
  "related_bill_id": null,
  "suggested_related_bill_id": null,
  "possible_duplicate_of": null,
  "rule_source": "keyword",
  "is_low_confidence": false,
  "is_manual_locked": false,
  "reviewed_at": null,
  "source_bill_id": "8831",
  "external_txn_id": null,
  "source_ref": null,
  "recurring_rule_id": null,
  "deleted_at": null,
  "created_at": "2026-12-27T04:10:12+08:00",
  "updated_at": "2026-12-27T04:10:12+08:00"
}
```

#### `GET /api/v1/bills`

查询参数：

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `month` | string | — | `YYYY-MM`，按 `biz_date` 过滤 |
| `from` / `to` | string | — | `YYYY-MM-DD`，按 `biz_date` 闭区间过滤（与 `month` 互斥，同时传返回 400） |
| `category_code` | string | — | 精确过滤单一分类 |
| `tx_type` | string | — | 精确过滤交易类型 |
| `channel` | string | — | 精确过滤渠道 |
| `review_only` | bool | `false` | `true` 时应用 §4.6 抽检谓词（额外条件 `reviewed_at IS NULL`），并强制不折叠（忽略 `group_meals`） |
| `group_meals` | bool | `false` | `true` 时**仅**折叠 `category_code='meal'` 且 `tx_type='expense'` 的账单 |
| `include_deleted` | bool | `false` | 仅详情排查用，PWA 默认不传 |
| `page` / `page_size` | int | `1` / `50` | `page_size` 1–200，超过返回 400 |
| `sort` | string | `biz_date_desc` | `biz_date_desc`（`biz_date DESC, pay_time DESC, id DESC`）或 `biz_date_asc` |

响应 `200`（`group_meals=true` 示例；`items` 为 `MealGroup | Bill` 联合，按 `item_type` 区分；`total` 为顶层条目总数）：

```json
{
  "page": 1,
  "page_size": 50,
  "total": 1,
  "items": [
    {
      "item_type": "meal_group",
      "group_key": "meal:2026-12-27:breakfast",
      "biz_date": "2026-12-27",
      "category_code": "meal",
      "sub_tag": "breakfast",
      "total_amount_cents": 1300,
      "count": 2,
      "items": [
        {
          "id": 1030,
          "channel": "wechat",
          "source_type": "sync",
          "direction": "out",
          "tx_type": "expense",
          "amount_cents": 600,
          "currency": "CNY",
          "raw_payee": "包子铺",
          "raw_text": "包子铺 | 鲜肉包",
          "category_code": "meal",
          "sub_tag": "breakfast",
          "biz_date": "2026-12-27",
          "pay_time": "2026-12-27T07:45:00+08:00",
          "account_from": "微信零钱",
          "account_to": null,
          "note": "",
          "related_bill_id": null,
          "suggested_related_bill_id": null,
          "possible_duplicate_of": null,
          "rule_source": "time_guess",
          "is_low_confidence": false,
          "is_manual_locked": false,
          "reviewed_at": null,
          "source_bill_id": "8840",
          "external_txn_id": null,
          "source_ref": null,
          "recurring_rule_id": null,
          "deleted_at": null,
          "created_at": "2026-12-27T09:10:02+08:00",
          "updated_at": "2026-12-27T09:10:02+08:00"
        },
        {
          "id": 1029,
          "channel": "wechat",
          "source_type": "sync",
          "direction": "out",
          "tx_type": "expense",
          "amount_cents": 700,
          "currency": "CNY",
          "raw_payee": "豆浆店",
          "raw_text": "豆浆店 | 豆浆",
          "category_code": "meal",
          "sub_tag": "breakfast",
          "biz_date": "2026-12-27",
          "pay_time": "2026-12-27T07:40:00+08:00",
          "account_from": "微信零钱",
          "account_to": null,
          "note": "",
          "related_bill_id": null,
          "suggested_related_bill_id": null,
          "possible_duplicate_of": null,
          "rule_source": "time_guess",
          "is_low_confidence": false,
          "is_manual_locked": false,
          "reviewed_at": null,
          "source_bill_id": "8839",
          "external_txn_id": null,
          "source_ref": null,
          "recurring_rule_id": null,
          "deleted_at": null,
          "created_at": "2026-12-27T09:10:02+08:00",
          "updated_at": "2026-12-27T09:10:02+08:00"
        }
      ]
    }
  ]
}
```

> `group_meals=false` 时：`items` 为 `Bill[]`（无 `item_type` 包装）。`group_meals=true` 时非 `meal` 条目以 `{"item_type":"bill","bill":{...Bill...}}` 出现。

#### `GET /api/v1/bills/{id}`

响应 `200`：`Bill` 对象（同上）。不存在或 `deleted_at` 非空且未传 `include_deleted` 时 `404`：

```json
{ "code": "NOT_FOUND", "message": "bill 1024 not found" }
```

#### `POST /api/v1/bills`（手工记账 / 任意历史日期补录）

请求（`pay_time` 省略时取当前服务器时间；`channel` 仅允许 `manual`，省略即 `manual`）：

```json
{
  "pay_time": "2026-12-20T12:30:00+08:00",
  "amount_cents": 2800,
  "direction": "out",
  "tx_type": "expense",
  "category_code": "meal",
  "sub_tag": "lunch",
  "raw_payee": "食堂",
  "raw_text": "",
  "note": "现金补录",
  "account_from": "现金",
  "account_to": null,
  "related_bill_id": null
}
```

服务端规则：`biz_date = (pay_time − 4h).date()`；强制 `source_type='manual'`、`rule_source='manual'`、`channel='manual'`、`is_manual_locked=1`、`is_low_confidence=0`、`reviewed_at=now`；若 `tx_type != 'expense'` 则 `category_code` 必须为 `other` 且 `sub_tag=''`；`expense` 必须使用启用分类并校验 `sub_tag`。

响应 `201`：

```json
{
  "id": 1100,
  "channel": "manual",
  "source_type": "manual",
  "direction": "out",
  "tx_type": "expense",
  "amount_cents": 2800,
  "currency": "CNY",
  "raw_payee": "食堂",
  "raw_text": "",
  "category_code": "meal",
  "sub_tag": "lunch",
  "biz_date": "2026-12-20",
  "pay_time": "2026-12-20T12:30:00+08:00",
  "account_from": "现金",
  "account_to": null,
  "note": "现金补录",
  "related_bill_id": null,
  "suggested_related_bill_id": null,
  "possible_duplicate_of": null,
  "rule_source": "manual",
  "is_low_confidence": false,
  "is_manual_locked": true,
  "reviewed_at": "2026-12-27T09:20:00+08:00",
  "source_bill_id": null,
  "external_txn_id": null,
  "source_ref": null,
  "recurring_rule_id": null,
  "deleted_at": null,
  "created_at": "2026-12-27T09:20:00+08:00",
  "updated_at": "2026-12-27T09:20:00+08:00"
}
```

校验失败 `400`：

```json
{ "code": "INVALID_REQUEST", "message": "category_code must be 'other' when tx_type != 'expense'" }
```

#### `PATCH /api/v1/bills/{id}`

可传字段（白名单，至少传一个）：`tx_type`、`category_code`、`sub_tag`、`note`、`related_bill_id`、`account_from`、`account_to`、`possible_duplicate_of`、`reviewed`（bool）、`is_manual_locked`（bool）。

规则：

- 修改任一业务字段（`tx_type/category_code/sub_tag/note/related_bill_id/account_from/account_to/possible_duplicate_of`）→ 自动 `is_manual_locked = 1`；同时校验 `direction × tx_type` 合法、`related_bill_id` 指向未删除 `expense` 且非自身、`sub_tag` 合法。
- `is_manual_locked`：**不传**时按上面的自动规则；显式传 `true` 只置锁；显式传 `false` **只能单独传**（可带 `reviewed`），服务端解锁并按当前 `rules.yaml` 重算该账单（等同于单笔 reclassify）；与其他业务字段同时传返回 `400`。
- `reviewed: true` → 回写 `reviewed_at = now`；`reviewed: false` → 清空 `reviewed_at`。仅传 `reviewed` 时不置锁。
- 幂等：同字段重复提交结果一致；冲突以 `updated_at` 变化体现。

**示例 A：流水微调（改分类）** 请求：

```json
{
  "tx_type": "expense",
  "category_code": "meal",
  "sub_tag": "lunch",
  "note": "实际是午饭"
}
```

响应 `200`（返回完整 `Bill`，关键变化如下）：

```json
{
  "id": 1024,
  "channel": "wechat",
  "source_type": "sync",
  "direction": "out",
  "tx_type": "expense",
  "amount_cents": 1500,
  "currency": "CNY",
  "raw_payee": "瑞幸咖啡",
  "raw_text": "瑞幸咖啡 | 生椰拿铁",
  "category_code": "meal",
  "sub_tag": "lunch",
  "biz_date": "2026-12-27",
  "pay_time": "2026-12-27T08:15:00+08:00",
  "account_from": "微信零钱",
  "account_to": null,
  "note": "实际是午饭",
  "related_bill_id": null,
  "suggested_related_bill_id": null,
  "possible_duplicate_of": null,
  "rule_source": "keyword",
  "is_low_confidence": false,
  "is_manual_locked": true,
  "reviewed_at": null,
  "source_bill_id": "8831",
  "external_txn_id": null,
  "source_ref": null,
  "recurring_rule_id": null,
  "deleted_at": null,
  "created_at": "2026-12-27T04:10:12+08:00",
  "updated_at": "2026-12-27T09:25:00+08:00"
}
```

**示例 B：周度抽检确认（仅回写 `reviewed_at`，不置锁）** 请求：

```json
{ "reviewed": true }
```

响应 `200` 中 `"is_manual_locked": false`、`"reviewed_at": "2026-12-27T09:26:00+08:00"`（其余字段同前）。

**示例 C：解锁并按当前规则重算** 请求：

```json
{ "is_manual_locked": false }
```

响应 `200`（按规则重算后的分类与 `rule_source`）：

```json
{
  "id": 1024,
  "channel": "wechat",
  "source_type": "sync",
  "direction": "out",
  "tx_type": "expense",
  "amount_cents": 1500,
  "currency": "CNY",
  "raw_payee": "瑞幸咖啡",
  "raw_text": "瑞幸咖啡 | 生椰拿铁",
  "category_code": "snack",
  "sub_tag": "",
  "biz_date": "2026-12-27",
  "pay_time": "2026-12-27T08:15:00+08:00",
  "account_from": "微信零钱",
  "account_to": null,
  "note": "实际是午饭",
  "related_bill_id": null,
  "suggested_related_bill_id": null,
  "possible_duplicate_of": null,
  "rule_source": "keyword",
  "is_low_confidence": false,
  "is_manual_locked": false,
  "reviewed_at": "2026-12-27T09:26:00+08:00",
  "source_bill_id": "8831",
  "external_txn_id": null,
  "source_ref": null,
  "recurring_rule_id": null,
  "deleted_at": null,
  "created_at": "2026-12-27T04:10:12+08:00",
  "updated_at": "2026-12-27T09:27:00+08:00"
}
```

非法组合示例 `400`：

```json
{ "code": "INVALID_REQUEST", "message": "is_manual_locked=false cannot be combined with editable fields" }
```

#### `DELETE /api/v1/bills/{id}`（软删除）

响应 `200`：

```json
{
  "id": 1024,
  "deleted_at": "2026-12-27T09:30:00+08:00",
  "related_bill_ids": [1025]
}
```

> `related_bill_ids` 为仍指向该账单的 `split_in/refund` 等账单 id（不级联删除，仅提示）；重复删除幂等返回同一 `deleted_at`。

#### `POST /api/v1/bills/{id}/restore`

无请求体。响应 `200`：清空 `deleted_at` 后的完整 `Bill`（`deleted_at: null`）。

#### `POST /api/v1/reclassify`

请求（`month` 必填，`dry_run` 默认 `true` 以安全预览；`dry_run:false` 才写库）：

```json
{ "month": "2026-12", "dry_run": true }
```

处理范围：`deleted_at IS NULL AND is_manual_locked = 0`；`source_type = 'recurring'` 的账单不重算（计入 `skipped_recurring`）；重算字段：`tx_type`、`category_code`、`sub_tag`、`rule_source`、`is_low_confidence`、`suggested_related_bill_id`；`related_bill_id` 仅在重算后 `tx_type` 不再是 `split_in/refund` 时清空（否则保留）；不改 `note`、`possible_duplicate_of`、`reviewed_at`、`is_manual_locked`。每笔变更写 `bill_events(reclassify)`。

响应 `200`（`dry_run=true` 示例）：

```json
{
  "month": "2026-12",
  "dry_run": true,
  "scanned": 128,
  "changed": 2,
  "skipped_locked": 2,
  "skipped_recurring": 4,
  "applied": false,
  "diff": [
    {
      "bill_id": 1001,
      "before": {
        "tx_type": "expense",
        "category_code": "snack",
        "sub_tag": "",
        "rule_source": "keyword",
        "is_low_confidence": false,
        "suggested_related_bill_id": null
      },
      "after": {
        "tx_type": "expense",
        "category_code": "meal",
        "sub_tag": "lunch",
        "rule_source": "keyword",
        "is_low_confidence": false,
        "suggested_related_bill_id": null
      }
    },
    {
      "bill_id": 1040,
      "before": {
        "tx_type": "transfer",
        "category_code": "other",
        "sub_tag": "",
        "rule_source": "default",
        "is_low_confidence": true,
        "suggested_related_bill_id": null
      },
      "after": {
        "tx_type": "split_in",
        "category_code": "other",
        "sub_tag": "",
        "rule_source": "keyword",
        "is_low_confidence": true,
        "suggested_related_bill_id": 1001
      }
    }
  ]
}
```

> `dry_run=false` 时返回同样结构，`"dry_run": false, "applied": true`；事务原子写入，任一失败回滚并返回 `500`。

#### `POST /api/v1/bills/batch_import`（CSV 疑似漏记补录）

请求（`source_refs` 必须来自同一 `reconcile_id` 的 `missing[]`）：

```json
{
  "reconcile_id": 17,
  "source_refs": ["csv:9f2c4b1a7d0e6f5588aa11bb22cc33dd44ee55ff6677889900aabbccddeeff00"]
}
```

服务端：按 `source_ref` 从 `reconcile_runs.missing_payload_json` 取行；逐行 `tx_type` 判定与分类；`channel` 取 `suggested_channel`，`source_type='csv_diff'`，`rule_source='import'`，`is_manual_locked=0`，`source_ref` 幂等；若 `source_ref` 已存在则计入 `skipped_duplicates`。

响应 `200`：

```json
{
  "reconcile_id": 17,
  "requested": 2,
  "inserted": 1,
  "skipped_duplicates": 1,
  "bills": [
    {
      "id": 1201,
      "channel": "wechat",
      "source_type": "csv_diff",
      "direction": "out",
      "tx_type": "expense",
      "amount_cents": 1800,
      "currency": "CNY",
      "raw_payee": "沙县小吃",
      "raw_text": "沙县小吃 | 拌面套餐",
      "category_code": "meal",
      "sub_tag": "lunch",
      "biz_date": "2026-12-05",
      "pay_time": "2026-12-05T12:31:00+08:00",
      "account_from": null,
      "account_to": null,
      "note": "",
      "related_bill_id": null,
      "suggested_related_bill_id": null,
      "possible_duplicate_of": null,
      "rule_source": "import",
      "is_low_confidence": false,
      "is_manual_locked": false,
      "reviewed_at": null,
      "source_bill_id": null,
      "external_txn_id": null,
      "source_ref": "csv:9f2c4b1a7d0e6f5588aa11bb22cc33dd44ee55ff6677889900aabbccddeeff00",
      "recurring_rule_id": null,
      "deleted_at": null,
      "created_at": "2026-12-27T09:40:00+08:00",
      "updated_at": "2026-12-27T09:40:00+08:00"
    }
  ]
}
```

`source_ref` 不在该 `reconcile_id` 中 `400`：

```json
{ "code": "INVALID_REQUEST", "message": "source_ref not found in reconcile run" }
```

---

### 8.5 CSV 对账

#### `POST /api/v1/reconcile/csv`

`multipart/form-data`：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `file` | 是 | 微信/支付宝导出的 CSV 账单文件（编码自动探测；**不限文件大小**） |
| `channel` | 否 | `auto`（默认）/ `wechat` / `alipay`；`auto` 按表头特征识别，失败则记 `other` 并使用通用 CS 列名 |

响应 `200`（示例数值自洽：有效 CSV 行 8，库内 8，匹配 7，漏记 1，多记 1，忽略 1）：

```json
{
  "reconcile_id": 17,
  "channel": "wechat",
  "filename": "微信支付账单(20261201-20261231).csv",
  "file_sha256": "6f3a0b2c8d1e4f5a6b7c8d9e0f1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c",
  "date_from": "2026-12-01",
  "date_to": "2026-12-27",
  "csv_rows": 9,
  "ignored_rows": 1,
  "db_rows": 8,
  "matched_rows": 7,
  "missing_count": 1,
  "extra_count": 1,
  "missing": [
    {
      "source_ref": "csv:9f2c4b1a7d0e6f5588aa11bb22cc33dd44ee55ff6677889900aabbccddeeff00",
      "row_no": 5,
      "pay_time": "2026-12-05T12:31:00+08:00",
      "biz_date": "2026-12-05",
      "amount_cents": 1800,
      "direction": "out",
      "raw_payee": "沙县小吃",
      "raw_text": "沙县小吃 | 拌面套餐",
      "suggested_channel": "wechat"
    }
  ],
  "extra_in_db": [
    {
      "bill_id": 998,
      "biz_date": "2026-12-08",
      "amount_cents": 2500,
      "direction": "out",
      "channel": "wechat",
      "raw_payee": "",
      "note": ""
    }
  ]
}
```

> 说明：`db_rows` 为比较范围内库内记录数（仅 `wechat`/`csv` 渠道、`tx_type IN ('expense','split_in','refund','income')`、非删除、日期在区间内）；`manual` 与其他渠道不参与比对。多次上传各自生成 `reconcile_id`，不互相影响，也不自动修改任何账单。

---

### 8.6 统计

#### `GET /api/v1/stats/monthly?month=YYYY-MM`

`month` 省略时取服务器当前 `biz_date` 所在月。响应 `200`：

```json
{
  "month": "2026-12",
  "as_of_biz_date": "2026-12-27",
  "net_expense_cents": 315000,
  "income_cents": 150000,
  "by_cost_type": {
    "rigid": 210000,
    "elastic": 85000,
    "invest": 20000
  },
  "by_category": [
    { "category_code": "meal", "name": "正餐饮食", "cost_type": "rigid", "net_expense_cents": 160000, "count": 42 },
    { "category_code": "housing", "name": "居住固定", "cost_type": "rigid", "net_expense_cents": 30000, "count": 2 },
    { "category_code": "transport", "name": "交通出行", "cost_type": "rigid", "net_expense_cents": 12000, "count": 18 },
    { "category_code": "medical", "name": "医疗健康", "cost_type": "rigid", "net_expense_cents": 8000, "count": 3 },
    { "category_code": "ai_infra", "name": "AI 与技术设施", "cost_type": "invest", "net_expense_cents": 20000, "count": 4 },
    { "category_code": "snack", "name": "零食饮品", "cost_type": "elastic", "net_expense_cents": 20000, "count": 15 },
    { "category_code": "shopping", "name": "日用购物", "cost_type": "elastic", "net_expense_cents": 30000, "count": 9 },
    { "category_code": "social", "name": "娱乐社交", "cost_type": "elastic", "net_expense_cents": 15000, "count": 5 },
    { "category_code": "learning", "name": "学习考试", "cost_type": "elastic", "net_expense_cents": 5000, "count": 1 },
    { "category_code": "other", "name": "其他/待归类", "cost_type": "elastic", "net_expense_cents": 15000, "count": 7 }
  ],
  "budget_status": {
    "has_budget": true,
    "observation_mode": false,
    "total_elastic_limit_cents": 120000,
    "elastic_net_expense_cents": 85000,
    "scheduled_elastic_pending_cents": 3000,
    "remaining_elastic_cents": 32000,
    "remaining_days": 5,
    "today_safety_line_cents": 6400,
    "today_spent_cents": 3500,
    "over_budget": false,
    "warning_level": "normal"
  },
  "today": {
    "biz_date": "2026-12-27",
    "spent_cents": 3500
  },
  "small_freq_summary": {
    "threshold_cents": 3000,
    "count": 18,
    "cents": 32500
  }
}
```

口径补充：

- `small_freq_summary`：`amount_cents <= 3000` 且 `tx_type = 'expense'` 且非删除、当月按 `biz_date` 的笔数与金额合计（不含 `split_in/refund` 冲抵；阈值含等于 3000 分）。
- 查询非当前月：`budget_status.remaining_days = 0`、`budget_status.today_safety_line_cents = null`、`budget_status.scheduled_elastic_pending_cents = 0`、`budget_status.today_spent_cents = null`；接口顶层 `today` 对象始终返回服务器当前日与当日已花，不随 `month` 变化。**因此 PWA 仅对当前月展示卡片①的安全线/今日已花。**
- 观察模式或无预算字段表现见 §5.4；`by_category` 之和与 `by_cost_type` 之和均等于 `net_expense_cents`（示例：210000+85000+20000 = 315000）。

#### `GET /api/v1/stats/rules?month=YYYY-MM`

响应 `200`：

```json
{
  "month": "2026-12",
  "total_bills": 150,
  "low_confidence_count": 12,
  "unreviewed_count": 18,
  "by_rule_source": {
    "keyword": 110,
    "payee_map": 8,
    "time_guess": 20,
    "default": 6,
    "manual": 4,
    "recurring": 2,
    "import": 0
  },
  "by_tx_type": {
    "expense": 130,
    "split_in": 5,
    "refund": 3,
    "transfer": 6,
    "lend": 1,
    "repay": 2,
    "income": 3
  }
}
```

---

### 8.7 预算

#### `GET /api/v1/budgets/{month}`

`month` 必须为 `YYYY-MM`。若该月无记录但存在更早月份记录，会幂等继承最近月份的额度并创建当月记录（`observation_mode = 0`）。响应 `200`：

```json
{
  "month": "2026-12",
  "has_budget": true,
  "total_elastic_limit_cents": 120000,
  "observation_mode": false,
  "created_at": "2026-12-01T04:00:05+08:00",
  "updated_at": "2026-12-01T04:00:05+08:00"
}
```

从未设置过预算时：

```json
{
  "month": "2026-12",
  "has_budget": false,
  "total_elastic_limit_cents": null,
  "observation_mode": false,
  "created_at": null,
  "updated_at": null
}
```

#### `PUT /api/v1/budgets/{month}`

请求（两个字段至少传一个；`observation_mode` 省略时：首次创建首月默认 `true`，其余默认 `false`，已有记录保持原值）：

```json
{ "total_elastic_limit_cents": 120000, "observation_mode": true }
```

响应 `200`：

```json
{
  "month": "2026-12",
  "has_budget": true,
  "total_elastic_limit_cents": 120000,
  "observation_mode": true,
  "created_at": "2026-12-01T04:00:05+08:00",
  "updated_at": "2026-12-27T09:50:00+08:00"
}
```

非法月份/金额 `400`：

```json
{ "code": "INVALID_REQUEST", "message": "total_elastic_limit_cents must be >= 0" }
```

---

### 8.8 周期账单

**RecurringRule 对象**

```json
{
  "id": 3,
  "name": "云服务器包月",
  "amount_cents": 5900,
  "direction": "out",
  "tx_type": "expense",
  "category_code": "ai_infra",
  "sub_tag": "",
  "day_of_month": 15,
  "next_run_at": "2027-01-15T04:05:00+08:00",
  "last_run_at": null,
  "last_run_status": null,
  "is_active": true,
  "note": "阿里云 ECS",
  "created_at": "2026-12-27T10:00:00+08:00",
  "updated_at": "2026-12-27T10:00:00+08:00"
}
```

#### `GET /api/v1/recurring`

响应 `200`：

```json
{ "items": [ { "id": 3, "name": "云服务器包月", "amount_cents": 5900, "direction": "out", "tx_type": "expense", "category_code": "ai_infra", "sub_tag": "", "day_of_month": 15, "next_run_at": "2027-01-15T04:05:00+08:00", "last_run_at": null, "last_run_status": null, "is_active": true, "note": "阿里云 ECS", "created_at": "2026-12-27T10:00:00+08:00", "updated_at": "2026-12-27T10:00:00+08:00" } ] }
```

#### `POST /api/v1/recurring`

请求（`day_of_month` 为 1–31 或 `-1` 表月末；`next_run_at` 由服务端计算，不接收客户端值）：

```json
{
  "name": "云服务器包月",
  "amount_cents": 5900,
  "direction": "out",
  "tx_type": "expense",
  "category_code": "ai_infra",
  "sub_tag": "",
  "day_of_month": 15,
  "is_active": true,
  "note": "阿里云 ECS"
}
```

响应 `201`：`RecurringRule` 对象（同上，`next_run_at` 为 `2027-01-15T04:05:00+08:00`）。

#### `PATCH /api/v1/recurring/{id}`

可改字段：`name`、`amount_cents`、`direction`、`tx_type`、`category_code`、`sub_tag`、`day_of_month`、`is_active`、`note`。修改 `day_of_month` 时按 §4.7 重算 `next_run_at`；其他字段不影响已排期的 `next_run_at`。

请求：

```json
{ "amount_cents": 6900, "is_active": false }
```

响应 `200`：更新后的 `RecurringRule`（`amount_cents: 6900`, `is_active: false`，其余字段保持）。

#### `DELETE /api/v1/recurring/{id}`

物理删除规则（历史账单保留、`recurring_rule_id` 由外键置空）。响应 `200`：

```json
{ "id": 3, "deleted": true }
```

---

### 8.9 分类管理

**Category 对象**

```json
{
  "code": "custom_01",
  "name": "宠物",
  "cost_type": "elastic",
  "sort_order": 60,
  "is_active": true,
  "is_system": false,
  "created_at": "2026-12-27T10:10:00+08:00",
  "updated_at": "2026-12-27T10:10:00+08:00"
}
```

#### `GET /api/v1/categories`

响应 `200`（按 `sort_order, code`）：

```json
{
  "items": [
    { "code": "meal", "name": "正餐饮食", "cost_type": "rigid", "sort_order": 10, "is_active": true, "is_system": true, "created_at": "2026-12-27T00:00:00+08:00", "updated_at": "2026-12-27T00:00:00+08:00" },
    { "code": "ai_infra", "name": "AI 与技术设施", "cost_type": "invest", "sort_order": 50, "is_active": true, "is_system": true, "created_at": "2026-12-27T00:00:00+08:00", "updated_at": "2026-12-27T00:00:00+08:00" },
    { "code": "other", "name": "其他/待归类", "cost_type": "elastic", "sort_order": 99, "is_active": true, "is_system": true, "created_at": "2026-12-27T00:00:00+08:00", "updated_at": "2026-12-27T00:00:00+08:00" },
    { "code": "custom_01", "name": "宠物", "cost_type": "elastic", "sort_order": 60, "is_active": true, "is_system": false, "created_at": "2026-12-27T10:10:00+08:00", "updated_at": "2026-12-27T10:10:00+08:00" }
  ]
}
```

> 实际返回包含全部启用与停用分类（PWA 可分组显示）；示例仅列部分条目示意。

#### `POST /api/v1/categories`

请求（`code` 可省略，省略时服务端生成 `custom_<两位序号>`；`name` 全局唯一；`cost_type ∈ rigid|elastic|invest`）：

```json
{ "name": "宠物", "cost_type": "elastic", "sort_order": 60 }
```

响应 `201`：`Category` 对象（示例 `code: "custom_01"`）。

重名 `409`：

```json
{ "code": "CONFLICT", "message": "category name already exists" }
```

#### `PATCH /api/v1/categories/{code}`

仅可修改自定义分类的 `name`、`cost_type`、`sort_order`、`is_active`；系统分类返回 `403`。请求：

```json
{ "name": "宠物用品", "sort_order": 65, "is_active": true }
```

响应 `200`：更新后的 `Category`。

系统分类示例 `403`：

```json
{ "code": "FORBIDDEN", "message": "system category is immutable" }
```

#### `DELETE /api/v1/categories/{code}`

仅自定义分类；执行软停用（`is_active = false`），历史账单引用保留。响应 `200`：

```json
{ "code": "custom_01", "is_active": false }
```

---

### 8.10 导出

#### `GET /api/v1/export?format=csv|json&month=YYYY-MM&from=YYYY-MM-DD&to=YYYY-MM-DD`

- `format` 默认 `csv`；`month` / `from`+`to` 可选；未传则导出全部未删除账单。
- 返回文件下载：`Content-Disposition: attachment; filename="ledger-export-2026-12.csv"`（JSON 对应 `.json`）；导出内容与列表口径一致（不含软删除；金额为分）。
- `format=csv` 列顺序：`id,pay_time,biz_date,channel,source_type,direction,tx_type,amount_cents,currency,raw_payee,category_code,sub_tag,note,related_bill_id,rule_source,is_low_confidence,is_manual_locked,reviewed_at,account_from,account_to,created_at,updated_at`（UTF-8 BOM，RFC 4180 转义）。
- `format=json` 返回：

```json
{
  "exported_at": "2026-12-27T10:20:00+08:00",
  "month": "2026-12",
  "bills": [
    {
      "id": 1024,
      "channel": "wechat",
      "source_type": "sync",
      "direction": "out",
      "tx_type": "expense",
      "amount_cents": 1500,
      "currency": "CNY",
      "raw_payee": "瑞幸咖啡",
      "raw_text": "瑞幸咖啡 | 生椰拿铁",
      "category_code": "snack",
      "sub_tag": "",
      "biz_date": "2026-12-27",
      "pay_time": "2026-12-27T08:15:00+08:00",
      "account_from": "微信零钱",
      "account_to": null,
      "note": "",
      "related_bill_id": null,
      "suggested_related_bill_id": null,
      "possible_duplicate_of": null,
      "rule_source": "keyword",
      "is_low_confidence": false,
      "is_manual_locked": false,
      "reviewed_at": null,
      "source_bill_id": "8831",
      "external_txn_id": null,
      "source_ref": null,
      "recurring_rule_id": null,
      "deleted_at": null,
      "created_at": "2026-12-27T04:10:12+08:00",
      "updated_at": "2026-12-27T04:10:12+08:00"
    }
  ]
}
```

---

### 8.11 限流与 Nginx 约定

- Nginx `limit_req`：`/api/v1/auth/login` 5 r/min/IP；其余 `/api/v1/` 20 r/s/IP（burst 20）。
- `/api/v1/reconcile/csv` 与 `/api/v1/sync/upload`：`client_max_body_size 0`（分别满足「CSV 不限大小」与备份包上传）；其余位置 `client_max_body_size 20m`。
- 同源：Nginx 同域托管 `frontend/dist` 与反代 `/api/`、`/health`；不配置跨域响应头。
- TLS：证书自动续期（certbot/acme.sh）并配置 HSTS（`max-age=31536000`）。

---

## 9. 前端 PWA 页面清单

### 9.1 全局设计与状态

- 视觉：仅浅色主题；背景纯白或极浅灰白，正文深灰/深黑，强调色科技蓝；**不做暗色模式**（保证投影/日光下可读性）。
- 全局外壳：顶部栏（页面标题、月份切换、同步状态指示「最后同步 X 小时前」；`alert_active=true` 或 `last_status=failed` 时显示红色「同步异常」横幅，点击跳设置页）；底部/侧边导航（首页、流水、记一笔、抽检、对账、分类、设置）。
- 所有页面统一实现四种状态：**加载**（骨架屏/按钮 loading）、**空态**（文案 + 行动按钮，如「本月暂无记账，去记一笔」）、**错误**（展示接口 `message`，保留重试按钮）、**只读降级**（未登录跳转登录页）。
- 月份切换：首页、流水、对账、设置共享当前选中 `month`（默认服务器当前 `biz_date` 所在月；由首页 `as_of_biz_date` 校正客户端时钟）；非当前月时首页卡片①显示「仅当前月可看今日安全线/今日已花」。
- PWA 基础：`manifest.webmanifest`（`name`、`short_name`、`theme_color`、`background_color`、图标 192/512、`display: "standalone"`、`start_url: "/"`）；最小 Service Worker 仅缓存应用外壳（HTML/JS/CSS/图标），API 请求一律 `network-only`，离线时展示「离线，无法连接服务端」提示；HTTPS 必须。

### 9.2 页面 / 模块清单

| # | 路由 | 页面/模块 | 主要功能 | 使用接口 | 关键交互与状态 |
| --- | --- | --- | --- | --- | --- |
| 1 | `/login` | 登录页 | 输入访问口令登录；校验会话 | `POST /auth/login`、`GET /auth/me` | 口令错误显示 401 `message`；成功后跳 `redirect` 或 `/`；登录按钮 loading |
| 2 | `/` | 首页看板 | 4 张体感卡、三色构成条、同步状态横幅、待抽检/同步异常提醒 | `GET /stats/monthly`、`GET /sync/status` | 见 §9.3；无预算隐藏安全线/预算卡；观察模式只显示今日已花且无红色告警；`net_expense_cents <= 0` 时构成条显示空态 |
| 3 | `/bills` | 流水页 | 月度流水；餐次折叠（仅 `meal`）；展开看 `items[]`；单笔微调/删除/恢复；筛选 `tx_type/category_code/channel`；`review_only` 快速入口可跳抽检页 | `GET /bills`、`GET /bills/{id}`、`PATCH /bills/{id}`、`DELETE /bills/{id}`、`POST /bills/{id}/restore` | 默认 `group_meals=true`；折叠卡显示 `早餐 ¥13.00（2 笔）`，点击展开单笔；展开项可点「微调」打开表单（`tx_type`、`category_code`、`sub_tag`、`note`、`related_bill_id`、`account_from/to`、`reviewed`、解锁）；删除二次确认并提示受影响关联单数；非 `meal` 不折叠 |
| 4 | `/bills/new` | 记一笔 / 历史补录 | 手工新建；支持任意历史 `pay_time`（日期 + 时间）；实时按 `biz_date=(pay_time−4h).date()` 预览业务日；`tx_type` 与 `direction` 联动（`expense/lend→out`，`split_in/refund/income/repay→in`，`transfer→任意`）；非 `expense` 时分类锁定为「其他/待归类」；关联原单可选（`expense` 列表） | `POST /bills`、`GET /bills`（选择关联单/分类） | 金额输入元、提交转分（避免浮点：字符串解析两位小数）；提交成功跳流水并高亮新记录；400 错误就地展示 |
| 5 | `/review` | 周度抽检页 | 列出待抽检账单（`time_guess` / `default` / `is_low_confidence=1` 且 `reviewed_at IS NULL`）；显示原文摘要、当前分类、候选关联单（`suggested_related_bill_id` 与近 48h `expense` 候选）；三种动作：确认无误 / 修改并确认 / 标记重复并移除统计 | `GET /bills?review_only=true`、`PATCH /bills/{id}`、`DELETE /bills/{id}` | 确认：`PATCH {"reviewed":true}`（不置锁）；修改：表单 + `reviewed:true`（置锁）；标记重复：先 `PATCH {"possible_duplicate_of": id, "reviewed": true}`，成功后 `DELETE /bills/{id}` 软删除；操作成功后从列表移除并更新计数；空态「本周没有待抽检账单」；加载/错误重试 |
| 6 | `/categories` | 分类管理 | 展示系统分类（只读）与自定义分类；新建自定义分类（名称、`cost_type` 三选一、排序）；改名/排序/停用/恢复自定义分类 | `GET /categories`、`POST /categories`、`PATCH /categories/{code}`、`DELETE /categories/{code}` | 系统分类无编辑/删除按钮；新建重名 409 提示；停用后不再参与自动分类，历史账单仍显示名称；空态仅系统分类时隐藏空提示 |
| 7 | `/reconcile` | 月末 CSV 对账页 | 可选上传微信/支付宝 CSV（`channel=auto/wechat/alipay`）；展示统计（CSV 行数/忽略行/匹配/漏记/多记）；勾选疑似漏记行 → 补录；显示疑似多记 DB 账单；多次上传各自独立结果 | `POST /reconcile/csv`、`POST /bills/batch_import`、`GET /bills/{id}`（查看多记详情） | 上传不限制大小但显示进度/解析中状态；文件格式错误 400 展示原因；补录按钮 loading 与结果（`inserted` / `skipped_duplicates`）；空态「尚未上传 CSV」；页面明示「对账为可选、不自动改账」 |
| 8 | `/settings` | 预算与设置页（含周期账单/同步/导出） | ① 当月预算额度（元↔分）、`observation_mode` 开关与说明；② 周期账单规则列表/新建/编辑/停用/删除；③ WebDAV 地址、用户名、密码（留空不改）、同步时间、告警阈值（同步失败 36–48，默认 40；备份过期 24–720，默认 168）；④「立即同步」按钮与同步结果/状态；⑤ 导出 CSV/JSON | `GET/PUT /budgets/{month}`、`GET/POST/PATCH/DELETE /recurring`、`GET/PUT /settings/webdav`、`POST /sync/webdav`、`GET /sync/status`、`GET /export` | 保存预算后刷新首页；观察模式开关旁写清「关闭后显示安全线与红色告警」；同步按钮禁用防重复点击，返回 `status`/计数逐项展示，失败展示 `error_message`；周期账单表单校验 `day_of_month` 1–31 或 `-1`（月末）；导出按钮走浏览器下载 |
| 9 | 全局 | 安装与离线 | PWA 安装引导（Android Chrome/Edge 添加到主屏）；离线外壳与「离线」提示；404 路由；主题仅浅色 | — | 仅 HTTPS 下可安装；Service Worker 不缓存 API 数据；离线不写操作，恢复后刷新 |

### 9.3 首页 4 张体感卡与三色构成条

数据来源统一 `GET /api/v1/stats/monthly?month=<选中月>`：

| 卡片 | 标题 | 取值字段 | 展示规则 |
| --- | --- | --- | --- |
| ① | 今日安全线 / 今日已花 | `budget_status.today_safety_line_cents`、`today.spent_cents` | 仅当前月展示；`has_budget=false` 或非当前月 → 显示「未设置预算」/「仅当前月」；`observation_mode=true` → 只显示「今日已花 ¥X」，隐藏安全线数值且无红色告警 |
| ② | 本月弹性剩余 | `budget_status.remaining_elastic_cents`、`total_elastic_limit_cents` | 有预算：显示剩余/额度/进度；`remaining_elastic_cents = 0` 显示「弹性预算已用尽」（非红字，观察模式更不告警）；无预算：显示「未设置预算」+ 去设置按钮；`observation_mode=true` 使用中性色 |
| ③ | 刚性底线已用 | `by_cost_type.rigid` | 显示净额与占 `net_expense_cents` 比例；无数据时 `¥0.00` |
| ④ | AI 与技术投入 | `by_cost_type.invest` | 显示净额与占 `net_expense_cents` 比例；无数据时 `¥0.00` |

- **三色构成条**：按 `by_cost_type.rigid / elastic / invest` 占 `net_expense_cents` 的比例绘制；`net_expense_cents <= 0` 时显示空态，不绘制负比例。图例展示三色与金额；点击图例可跳流水页并带 `tx_type`/分类筛选（可选）。
- `warning_level` 颜色约定：`normal` 中性；`near_limit` 琥珀色；`over_budget` 红色；`observation_mode=true` 一律中性。

---

## 10. 非功能、安全隐私、部署、观测与验收

### 10.1 性能与可用性

- 个人规模数据（≤ 20,000 笔账单）：核心查询接口（`GET /bills`、`GET /stats/monthly`、`GET /categories`、`GET /budgets/{month}`）P95 **< 300ms**（本地/同区域内网压测）。
- 单机部署，无高可用/自动故障转移承诺（与「不做异机容灾」一致）；进程由 systemd 拉起，异常退出自动重启。
- 同步任务串行执行：同一时间只允许一个 sync 运行（进程内锁即可，因单 worker）；手动触发在定时任务执行中时排队或返回 409 `CONFLICT`？**约定：同步互斥，重入返回 409**。

### 10.2 安全

- PWA 访问口令：环境变量 `APP_ACCESS_PASSWORD_HASH`（argon2id/bcrypt 哈希）；登录会话使用 `SESSION_SECRET` 签名（≥ 32 字节随机），Cookie `HttpOnly; Secure; SameSite=Strict; Path=/`，有效期 30 天。
- API Key：环境变量 `API_KEY` ≥ 32 字节随机；请求头 `X-API-Key`；常量时间比较；不写入前端、不写入日志。
- `/health` 只返回 `{"status":"ok"}`，不暴露版本/路径/数据库信息。
- CORS 仅同源；Nginx 反向代理；TLS 由 certbot/acme.sh 自动续期，开启 HSTS。
- Nginx 限流：登录 5 r/min/IP；其余 API 20 r/s/IP；上传接口不设 body 限制；其余 20m。
- 输入校验：所有金额为整数分且 >0；日期/月份格式正则；`related_bill_id` 类型校验；文件上传校验扩展名与 zip 结构；SQL 全部参数化。
- 错误响应不回显堆栈；500 日志含 `request_id`。

### 10.3 部署与运行时

- 环境：Ubuntu、Python 3.11+、Nginx、SQLite 3、`TZ=Asia/Shanghai`（systemd `Environment=TZ=Asia/Shanghai` 或容器 env）。
- 启动：`uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1`；**固定单 worker**，APScheduler 与 FastAPI 同进程，避免 Cron 多 worker 重复执行。
- SQLite：初始化执行 `PRAGMA journal_mode=WAL;`；每连接 `PRAGMA foreign_keys=ON; PRAGMA busy_timeout=5000;`。
- 备份与恢复：仅依赖 `backend/data/ledger.db` 文件与导出接口；运维可自行停服复制 `.db` 文件（PRD 不提供自动异机备份/快照 Cron）。
- 上传临时文件：reconcile CSV 与 sync 上传均落系统临时目录并在请求结束/失败后清理。
- 已具备 ICP 备案，部署只需要域名解析与 TLS 证书自动配置。

### 10.4 隐私与数据保护

- **入库前脱敏（`sanitizer.py`）**：对 `raw_text`（及来源拼接文本）在入库前执行：
  1. 银行卡号：连续 13–19 位数字（允许空格/连字符分隔）→ 仅保留后 4 位，如 `**** **** **** 1234`；
  2. 验证码/校验码：关键词 `验证码|校验码|动态码|OTP` 后 4–8 位字母数字 → 替换为 `******`；
  3. 其余原文保留（用于规则匹配）。
- **日志**：结构化日志不打印 `raw_text`、`raw_payee` 原文，不打印完整卡号、Cookie、API Key、口令；只打印 `bill_id`、路径、状态码、耗时、`request_id`。
- **`raw_text` 保留期**：默认 90 天，`raw_text_keep_days` 可配置（0 = 永久保留）；每日 04:00 清理任务清空超期账单的 `raw_text`。
- **访问边界**：服务仅经 Nginx 同源提供；`backend/data/ledger.db` 文件权限 600；WebDAV 密码只存服务端设置表且接口不回显；导出文件由用户自行保管（无云端副本）。
- 不调用第三方 AI/分析服务；数据不出自建服务器与 WebDAV。

### 10.5 可观测性

- 结构化 JSON 日志（stdout + 轮转文件）：字段 `ts, level, request_id, method, path, status, latency_ms, bill_id, sync_run_id, error_code`。
- `GET /health` 供反向代理/外部探活。
- `GET /api/v1/sync/status` + 告警（仅邮件）：连续 2 次定时同步失败、超过 36–48h（默认 40h）未成功拉取、或最新备份包文件时间戳超过 `backup_stale_threshold_hours`（默认 168h，可配 24–720h；`backup_file_stale`），发送邮件至 `ALERT_EMAIL_TO`；未配置 SMTP 时只写日志 + PWA 横幅，不发送其它渠道通知。
- 规则命中分布：`GET /api/v1/stats/rules` 用于调整 `rules.yaml`。
- 失败日志关键字：`DB_LOCKED`、`WEBDAV_*`、`UNSUPPORTED_BACKUP`、`SYNC_FAILED` 记录 `error_code` 便于 grep。

### 10.6 验收指标

| 指标 | 目标 / 定义 | 验证方式 |
| --- | --- | --- |
| 核心查询响应 P95 | < 300ms（`GET /bills`、`GET /stats/monthly`，个人规模数据） | 压测/计时日志统计 |
| WebDAV 同步无漏抓/错抓 | 试点期（≥1 个完整自然月）内，`AutoAccounting` 备份中属于本系统范围的每条账单在系统内恰好存在 1 条（`(channel, source_bill_id)` 唯一）；重复同步新增 0 笔；`skipped_invalid` 可解释 | 备份 DB 与 `/bills` 抽样比对 + 同步 run 计数核对 |
| 月末对账差异率 | 上传 CSV 时：`(missing_count + extra_count) / (csv_rows − ignored_rows) < 0.5%` | 至少 1 次月末对账结果 |
| 周度抽检改错率 | 抽检中被人工修改分类/类型的笔数 ÷ 已确认抽检笔数 < 10% | `bill_events(review_update)` 与 `reviewed_at` 统计 |
| 同步异常告警 | 满足告警条件后 ≤ 1 小时内触发一封邮件（已配置 SMTP 时）；未配置时 PWA 状态可见 | 故障演练（断 WebDAV/错误密钥/构造过期备份包文件名） |
| 安全验收 | 未登录访问 `/api/v1/*` 返回 401；PWA 源码/包中无 `API_KEY`；日志无 `raw_text` 原文；`/health` 仅 `{"status":"ok"}` | 代码审查 + curl 验证 |

---

## 11. 工程结构、测试与里程碑

### 11.1 推荐工程结构

```
auto-ledger/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI 入口、同源静态托管、request_id 中间件、异常处理
│   │   ├── config.py                # 环境变量（API_KEY、SESSION_SECRET、APP_ACCESS_PASSWORD_HASH、SMTP_*、ALERT_EMAIL_TO）
│   │   ├── db.py                    # SQLite 连接（PRAGMA foreign_keys/busy_timeout）、迁移执行
│   │   ├── migrations/
│   │   │   └── 001_init.sql         # §7 完整 DDL + 种子
│   │   ├── auth.py                  # 登录/会话/API Key 依赖
│   │   ├── routers/
│   │   │   ├── auth.py              # /auth/*
│   │   │   ├── sync.py              # /sync/* 与 /settings/webdav
│   │   │   ├── bills.py             # /bills/*、/reclassify
│   │   │   ├── reconcile.py         # /reconcile/csv
│   │   │   ├── stats.py             # /stats/monthly、/stats/rules
│   │   │   ├── budgets.py           # /budgets/{month}
│   │   │   ├── recurring.py         # /recurring/*
│   │   │   ├── categories.py        # /categories/*
│   │   │   └── export.py            # /export
│   │   ├── classifier.py            # tx_type 判定 + L0/L1/L2/L3（加载 rules.yaml，热加载）
│   │   ├── rules.yaml               # §6.5 规则文件
│   │   ├── rules_loader.py          # 校验与热加载（失败保留旧配置）
│   │   ├── sync_webdav.py           # WebDAV 列目录/下载最新 .pk
│   │   ├── backup_parser.py         # .pk 解压、auto.index 校验、auto.db 读取与 BillInfoModel 映射
│   │   ├── csv_reconcile.py         # 微信/支付宝 CSV 解析、多重集 Diff、source_ref
│   │   ├── sanitizer.py             # 脱敏与 raw_text 截断
│   │   ├── scheduler.py             # 04:10 同步、04:05 周期账单、04:00 清理/观察模式关闭、每小时告警检查
│   │   ├── notifier.py              # 仅邮件告警（SMTP；未配置时写日志）
│   │   └── services.py              # 账单事务、统计计算、预算公式、事件写入
│   ├── data/ledger.db               # 运行期生成（.gitignore）
│   ├── tests/
│   │   ├── test_classifier.py       # tx_type/L0-L3/时段边界/优先级/排除词/代付/AA
│   │   ├── test_sync_parser.py      # .pk 解析、BillType 映射、幂等、更新策略、脱敏
│   │   ├── test_reconcile.py        # CSV 双渠道解析、多重集 Diff、反复上传、source_ref
│   │   ├── test_budget_stats.py     # biz_date 边界、冲抵归因、三色恒等、安全线、观察模式
│   │   ├── test_api_contracts.py    # 各接口 200/400/401/404/409 契约与 JSON 字段
│   │   └── test_scheduler.py        # 周期账单防双计/月末/-1/错过/观察模式关闭
├── frontend/                        # Vue 3 + Vite + PWA（§9 页面）
└── deploy/
    ├── nginx.conf / ledger.service / .env.example / README.md
```

> 路由文件与 §8 接口分组一一对应；**不设无对应接口的 `admin.py`**（原 `admin.py` 职责已拆分到 `sync.py`、`budgets.py`、`recurring.py`、`categories.py`、`export.py`）。

### 11.2 测试用例清单（必须覆盖）

1. **`biz_date` 边界**：`03:59:59 → 前一天`、`04:00:00 → 当天`、跨月/跨年；`00:30` 夜宵归前一天。
2. **L0 冲突**：`罗森 咖啡` 按 `priority` 与关键词长度得到期望结果；`超市 奶茶`；`美团外卖 奶茶`；`星巴克 咖啡豆` 被 `exclude` 排除。
3. **L2 全覆盖**：六个窗口起止秒（`03:59/04:00`、`05:59/06:00`、`09:59/10:00`、`14:29/14:30`、`16:59/17:00`、`21:29/21:30`）与金额端点（`100/2000/800/4500/500/3500/5000`）；金额越界落 L3。
4. **`tx_type × direction`**：7 类合法/非法组合；表级 CHECK 拒绝非法组合。
5. **代付/AA**：同学先垫付我转出 → `expense` + `note=同学代付`；我先垫付同学转回 → `split_in` + 48h 候选 + `is_low_confidence=1`；无候选收款 → `transfer` + `is_low_confidence=1`；跨 48h 不产生候选。
6. **去重**：同 `source_bill_id` 重复同步不重复；同 `external_txn_id` 不插入；10 秒内同额两笔都保留且第二笔 `possible_duplicate_of` 指向第一笔；跨 10 秒不标记。
7. **同步更新**：未锁定单来源字段更新后重算；已锁定单保留人工分类；已软删单不被复活；非 CNY/其他账本跳过计数正确；`auto.index.version != 202` 报 `UNSUPPORTED_BACKUP`；CSV 补录账单在后续同步回补时绑定 `source_bill_id` 而不重复插入。
8. **冲抵与统计**：同月与跨月退款；无 `related_bill_id` 归 `other`；`rigid + elastic + invest == net_expense == Σ by_category`；`income` 单列；`transfer/lend/repay` 不影响净支出。
9. **预算/观察模式**：首月 PUT 未传观察模式默认 1；次月 1 日 04:00 关闭；新月份继承上月额度；无预算 `has_budget=false`；`remaining` 含待出账弹性周期预留且 `max(0,·)`；`over_budget/near_limit` 阈值；观察模式 `warning_level=normal` 且安全线为 null。
10. **周期账单**：`day_of_month=31` 在小月取月末；`-1` 月末；创建当日已过 04:05 取下一月；近期同分类近似金额存在则 `skipped_duplicate`；停机 >24h `skipped_missed` 不补记；并发/重复触发只记一次。
11. **CSV 对账**：微信/支付宝编码（GBK、UTF-8 BOM）与说明行跳过；`不计收支` 忽略；重复行按多重集计数；反复上传同一文件结果一致且不重复影响；`batch_import` 重复 `source_ref` 只入一次。
12. **接口与权限**：未登录 401、系统分类 PATCH/DELETE 403、`is_manual_locked=false` 与其他字段同传 400、`reclassify` 跳过锁定/周期单、`DELETE` 关联提示。
13. **调度与清理**：04:00 `raw_text` 清理按 `raw_text_keep_days`；告警条件（连续失败 2 次 / `no_success_overdue` 按 `alert_threshold_hours` / `backup_file_stale` 按 `backup_stale_threshold_hours`）能触发邮件，恢复后 `alert_active=false` 且 24h 去重生效；`PUT /settings/webdav` 两阈值各自区间校验（36–48 / 24–720）；同一时刻仅一个同步运行（重入 409）。
14. **脱敏**：完整卡号仅后 4 位；验证码打码；日志捕获断言无 `raw_text`、无 API Key。

### 11.3 里程碑（按功能点，不设代码行数）

| 里程碑 | 范围 | 交付物 | 退出条件 |
| --- | --- | --- | --- |
| M1 数据层与规则引擎 | DDL/迁移、`rules.yaml` 热加载、`tx_type` 判定、L0–L3、去重、脱敏、`biz_date`、预算/统计公式 | `migrations/001_init.sql`、`classifier.py`、`rules.yaml`、单测 | `test_classifier.py`、`test_budget_stats.py` 全通过；冲突/边界用例覆盖 |
| M2 同步与备份解析 | WebDAV 客户端、`.pk` 解析、`auto.db` 映射、幂等 upsert、`sync_runs/state`、告警、定时任务 | `sync_webdav.py`、`backup_parser.py`、`scheduler.py` | 用真实 4.0.1 备份包跑通；重复同步 0 新增；失败/告警演练通过 |
| M3 账单/对账/管理 API | 全部 §8 接口、登录鉴权、错误码、CSV 解析与多重集 Diff、批次补录、分类/预算/周期 CRUD、导出 | `routers/*`、`csv_reconcile.py` | `test_api_contracts.py`、`test_reconcile.py` 全通过；示例 JSON 与实际响应一致 |
| M4 PWA | §9 九个页面/模块、状态、登录、浅色主题、PWA manifest/SW | `frontend/` | 核心流程（看板→流水→微调→抽检→对账→设置）手工验收；离线提示与错误态可用 |
| M5 部署联调与试点 | systemd/Nginx/TLS/时区/备份配置；手机 OCR 模式与 WebDAV 配置；试点 **≥ 1 个完整自然月** | `deploy/`、试点记录 | 达成 §10.6 验收指标；完成至少 1 次月末 CSV 对账与 4 次周度抽检 |

---

## 12. 附录

### 12.1 微信 / 支付宝 CSV 字段映射

**通用解析步骤**：探测编码（UTF-8 BOM → UTF-8 → GBK）→ 逐行扫描找到表头行（同时包含「交易时间/交易对方/金额」或「交易号/交易对方/金额」等特征列）→ 读取数据行至遇到汇总/空行结束 → 每条交易行映射如下。`row_no` 为交易记录序号（从 1 开始，不含说明/表头/汇总行）。

**微信支付账单 CSV**

| 目标字段 | 来源列（别名） | 处理 |
| --- | --- | --- |
| `pay_time` | `交易时间` | 解析 `YYYY-MM-DD HH:MM:SS` 并按 `+08:00` 补偏移 |
| `biz_date` | 派生 | `(pay_time − 4h).date()` |
| `raw_payee` | `交易对方` | 去空白，截断 200 字符 |
| `raw_text` | `商品`、`交易类型`、`当前状态`、`备注` | 非空项以 ` \| ` 拼接，脱敏后截断 4096 |
| `direction` | `收/支` | `支出→out`；`收入→in`；`不计收支→忽略行`（`ignored_rows++`）；其他→无效行 |
| `amount_cents` | `金额(元)` | 去 `¥`、`,`、`元`、空白，按十进制字符串转分（`round(Decimal * 100)`） |
| `external_txn_id` | `交易单号` | 空串视为 NULL |
| `account_from` | `支付方式` | 可空 |
| `channel` | — | 固定 `wechat`（若手动指定 `channel` 则用指定值） |
| `source_ref` | 派生 | `csv:` + sha256(`channel\|biz_date\|amount_cents\|direction\|normalized_payee\|external_txn_id\|occurrence_index`)；`normalized_payee` 去空白小写；`occurrence_index` 为同一文件内相同前六项的出现序号（从 1 起） |

**支付宝账单 CSV**

| 目标字段 | 来源列（别名） | 处理 |
| --- | --- | --- |
| `pay_time` | `付款时间`（为空时用 `交易创建时间`） | 解析为 `+08:00` ISO 8601 |
| `biz_date` | 派生 | 同上 |
| `raw_payee` | `交易对方` | 同上 |
| `raw_text` | `商品名称`、`类型`、`交易状态`、`备注` | 同上 |
| `direction` | `收/支` | 同微信规则 |
| `amount_cents` | `金额（元）` / `金额(元)` | 去 `¥`、`,`、`元`、空白后转分 |
| `external_txn_id` | `交易号` | 空串视为 NULL |
| `account_from` | `收/付款方式`（若存在） | 可空 |
| `channel` | — | 固定 `alipay` |
| `source_ref` | 派生 | 同算法，`channel=alipay` |

- 表头匹配对全角/半角括号、空格不敏感（归一化后比较）。
- 说明行（如「微信支付账单明细」「支付宝交易记录明细查询」）、分隔线（`-----`）、汇总行（「共 N 笔」「收入合计」等）跳过；不计入 `csv_rows`。
- `csv_rows` = 成功解析并进入方向判定的交易行总数（含 `不计收支` 被忽略行）；`ignored_rows` = 被忽略的 `不计收支` 行数。

### 12.2 `AutoAccounting 4.0.1` 备份包解析与字段映射

**备份包结构**（由 `AutoAccounting/BackupFileManager` 生成，zip 格式，文件名 `backup_<versionName>(202)_<毫秒时间戳>.pk`）：

| 包内文件 | 用途 | 后端处理 |
| --- | --- | --- |
| `auto.index` | JSON：`{"version":202,"versionName":"4.0.1","packageName":"net.ankio.auto","packageVersion":...}` | 校验 `version == 202` 且 `packageName == "net.ankio.auto"`；不匹配则 `failed`（`UNSUPPORTED_BACKUP`） |
| `auto.db` | AutoAccounting Room 数据库导出文件（SQLite，表 `BillInfoModel`） | 只读打开，按 `id ASC` 读取 |
| `settings.xml` | 手机端 SharedPreferences 备份 | 不解析、不使用 |

**`BillInfoModel` → `bills` 映射**

| `BillInfoModel` 列 | 目标字段 | 规则 |
| --- | --- | --- |
| `id` | `source_bill_id` | 转字符串；与 `channel` 组成唯一幂等键 |
| `type` | 方向 / `tx_type` 提示 | 按下方 `BillType` 映射表 |
| `money` | `amount_cents` | `round(abs(money) × 100)`；≤ 0 计入 `skipped_invalid` |
| `fee` | — | V3 忽略（不计手续费、不影响金额） |
| `time` | `pay_time` / `biz_date` | 毫秒时间戳 → `Asia/Shanghai` → 带 `+08:00` ISO 8601；`biz_date=(pay_time−4h).date()` |
| `shopName` | `raw_payee` | 去首尾空白，截断 200 字符 |
| `shopItem`、`remark`、`tags` | `raw_text` | 非空项以 ` \| ` 拼接，脱敏后截断 4096；**忽略 `cateName`、`ruleName`**（不用手机端分类结果） |
| `app`、`channel` | `channel` | 含 `wechat/微信/com.tencent.mm` → `wechat`；含 `alipay/支付宝` → `alipay`；含 `sms/银行/银行短信` 或来源为短信 → `bank_sms`；否则 `other`（映射按小写包含匹配） |
| `accountNameFrom` | `account_from` | 空串存 NULL；截断 100 字符 |
| `accountNameTo` | `account_to` | 同上 |
| `currency` | `currency` | 支持纯字符串 `CNY` 或 JSON `{"code":"CNY",...}`；**空/缺失按 `CNY` 处理**；解析出的代码非 CNY 计入 `skipped_non_cny` 并跳过 |
| `bookName` | — | 不等于 `settings.source_book_name`（默认 `默认账本`）计入 `skipped_other_book` 并跳过 |
| `state` | 过滤条件 | 字符串枚举：`Wait2Edit` 跳过并计入 `skipped`；`Synced` / `Edited` 正常入库 |
| `auto`、`extendData`、`groupId` 等 | — | V3 忽略 |

**`BillType` → 方向 / `tx_type` 映射**（同步适配层的结构提示；最终仍可被 `rules.yaml` 的 `tx_type_rules` 覆盖）

| `BillInfoModel.type` | `direction` | 初始行为 |
| --- | --- | --- |
| `Expend` / `ExpendReimbursement` | `out` | `expense` → 进入 L0–L3 分类 |
| `ExpendLending` | `out` | `lend`；`category_code='other'` |
| `ExpendRepayment` | `out` | `transfer`；`category_code='other'` |
| `Transfer` | `out`（默认） | `transfer`；`category_code='other'`；`is_low_confidence=1`（方向未知提示） |
| `Income` | `in` | 不直接定 `tx_type`：走 `tx_type_rules` 与 §4.3 Step 3 入账默认分支 |
| `IncomeRefund` | `in` | `refund`；`category_code='other'` |
| `IncomeReimbursement` | `in` | `split_in`；`category_code='other'` |
| `IncomeLending` | `in` | `transfer`（借入占位，不计收支）；`category_code='other'` |
| `IncomeRepayment` | `in` | `repay`；`category_code='other'` |

> 枚举大小写以实际 `auto.db` 中 `type` 文本为准（Room 默认按枚举名存字符串，如 `Expend`）；解析时做枚举名匹配并忽略首尾空白，未知值计入 `skipped_invalid`。

### 12.3 `bill_events.event_type` 一览

| event_type | 触发 | actor |
| --- | --- | --- |
| `sync_insert` | 同步新增账单 | `system` |
| `sync_update` | 同步更新已有账单的来源字段/重算 | `system` |
| `manual_create` | `POST /bills` 手工新建/补录 | `user` |
| `manual_patch` | `PATCH /bills/{id}` 人工修改业务字段 | `user` |
| `review_update` | `PATCH` 仅 `reviewed` 确认/取消确认 | `user` |
| `reclassify` | `POST /reclassify` 实际写库（`dry_run=false`） | `user` |
| `csv_import` | `POST /bills/batch_import` 补录 | `user` |
| `delete` | `DELETE /bills/{id}` 软删除 | `user` |
| `restore` | `POST /bills/{id}/restore` 恢复 | `user` |

### 12.4 环境变量清单

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `API_KEY` | 是 | ≥ 32 字节随机；请求头 `X-API-Key` |
| `APP_ACCESS_PASSWORD_HASH` | 是 | PWA 登录口令的 argon2id/bcrypt 哈希 |
| `SESSION_SECRET` | 是 | ≥ 32 字节随机；会话 Cookie 签名 |
| `TZ` | 是 | 固定 `Asia/Shanghai` |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` / `SMTP_PASSWORD` / `SMTP_USE_TLS` / `ALERT_EMAIL_TO` | 否 | **唯一外部告警通道**：邮件告警（配齐后发送；未配置时仅日志 + PWA 横幅） |
| `DATA_DIR` | 否 | 默认 `backend/data`；SQLite 文件 `ledger.db` |

### 12.5 定稿确认清单（v3.0 无逻辑冲突核对）

- [x] 无 `POST /api/v1/ingest`、无 MacroDroid、无后端通知/回调按钮；采集仅 WebDAV 同步与备份上传。
- [x] 手机端只供原始字段；`tx_type` 与分类仅后端；手机端分类修改不回流。
- [x] `biz_date` 贯穿统计、首页安全线、CSV 对账、Cron、预算月份与清理任务。
- [x] `tx_type × direction` 在 DDL 与应用层双重约束；`expense + split_in + refund` 三分法恒等于净支出；`income` 单列；`transfer/lend/repay` 不计支出。
- [x] `other` 兜底分类存在且 `category_code NOT NULL`；自定义分类可按 active 状态参与/退出自动分类。
- [x] L2 时间窗 24 小时无缝、金额边界明确；L0 优先级/排除词明确；L3 落 `other` 并置低置信度。
- [x] 去重不丢单：`external_txn_id`/`source_bill_id`/`source_ref` 幂等；疑似重复只标 `possible_duplicate_of`。
- [x] 预算公式含周期预留与 `max(0, ·)`；观察模式默认 0、首月显式置 1、次月自动关闭、支持手动开关。
- [x] 周期账单 Cron 防双计、支持月末、错过不追溯。
- [x] CSV 对账不限大小、可多次、可选、不自动改账；补录幂等。
- [x] 同步告警、同步状态、最后同步时间、导出接口齐备；无自动异机备份承诺；ICP 备案不再列为前置。
- [x] 全部接口有 JSON 示例与错误码；WebDAV 设置、周期账单、分类管理、导出均有接口；路由文件与接口分组一一对应。
- [x] 日志脱敏、原文保留期、单 worker、WAL/busy_timeout、TZ、依赖版本、验收指标明确。

