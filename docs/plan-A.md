# 实施方案 A 执行计划清单（待确认，未开始执行）

> **实施更新（2026-12-27）**：用户已确认采用方案 A、阈值拆分（40h / 168h）与方案一目录结构；仓库根即 `Account-Book/`（方案一）。阶段 0–4 代码与测试已落地，M5 真机/部署/试点待用户提供真实 `.pk`、服务器与 SMTP 材料。见 `README.md`、`docs/traceability.md`。


> 决策基线：**路线 A（按需打开同步）** + 手机端 `AutoAccounting 4.0.1`「全自动记账」静默入账 + 后端规则引擎 + Vue 3 PWA。
> 基线文档：`个人无感自动记账系统 — 完整需求文档（PRD v3.0）.md`（下称 PRD）。
> 本文件仅列计划；未获确认前不创建 `auto-ledger/` 代码、不修改 PRD。

---

## 0. 方案 A 的运营口径（计划依据）

1. 手机端 `AutoAccounting` 后台运行（通知使用权 / 无障碍 / 短信 / 自启动 / 省电无限制 / 锁定后台），开启「全自动记账」：抓取即静默写入本地库（`state=Edited`），无逐笔确认弹窗；默认仅一条自动消失的 Toast（可在手机端关闭）。详见 PRD §3.2 第 4 条、§4.4。
2. 同步不要求每天打开 App：**想看账 / 周度抽检 / 月末复盘前，打开一次 AutoAccounting 再退出到后台**，触发 WebDAV 自动备份（5 分钟节流）；随后在 PWA 点「立即同步」或等次日 04:10 定时拉取。
3. 服务端每日 04:10 定时同步照常运行：WebDAV/网络/凭据故障仍按短阈值告警；**手机备份过期按长阈值告警**（避免“按需同步”被每日催邮件）。
4. 全部 `tx_type` 判定、分类、预算、统计、对账、修正只在后端 + PWA 完成；手机端本地分类不回流。

---

## 1. 阶段总览与顺序

| 阶段 | 名称 | 依赖 | 出口条件（可验证） |
| --- | --- | --- | --- |
| 0 | 定稿补丁与工程准备 | 用户确认本计划 | PRD 补丁通过一致性校验；`auto-ledger/` 骨架可导入、`pytest` 可运行 |
| 1 | M1 数据层与规则引擎 | 阶段 0 | `test_classifier.py`、`test_budget_stats.py` 全通过 |
| 2 | M2 备份同步、解析、调度、告警 | M1 | `test_sync_parser.py`、`test_scheduler.py` 全通过；重复同步 0 新增；告警/去重可触发 |
| 3 | M3 全部 API 与 CSV 对账 | M1、M2 | `test_api_contracts.py`、`test_reconcile.py` 全通过；响应字段与 PRD 示例一致 |
| 4 | M4 PWA 前端 | M3（接口稳定） | `npm run build` 成功；9 个页面/模块主流程手工验收通过；仅浅色主题 |
| 5 | M5 部署、真机联调、试点 | M2–M4 + 用户提供的真机材料 | 真机备份包可同步入库；邮件演练通过；试点 ≥ 1 个完整自然月并达成 PRD §10.6 |

> 关键路径：0 → 1 → 2 → 3 → 4 → 5；阶段 4 的静态页面/组件可在阶段 3 接口定型前先行开发（用 PRD JSON 示例做 mock），但联调验收必须在阶段 3 完成后。

---

## 2. 分阶段步骤清单

### 阶段 0：定稿补丁与工程准备

| 步骤 | 内容 | 涉及文件 / 模块 | 预期结果（验收方式） |
| --- | --- | --- | --- |
| 0.1 | **PRD 方案 A 补丁**：① 告警阈值拆分为两个（见 §3 待确认项 Q1）；② §9.2 设置页阈值文案同步；③ §11.2 测试项 13 同步；④ 文首修订摘要补一行“方案 A 定稿（按需同步）”。 | `个人无感自动记账系统 — 完整需求文档（PRD v3.0）.md` | 全文 `alert_threshold_hours` / `backup_stale_threshold_hours` 引用一致；SQL/JSON/表格校验脚本通过 |
| 0.2 | **建工程骨架**（对齐 PRD §11.1）：`auto-ledger/{backend,frontend,deploy}`；`backend/app/{routers,migrations}`、`backend/tests`；`requirements.txt`（fastapi、uvicorn、apscheduler、pyyaml、httpx、python-multipart、argon2-cffi、pytest）；`.gitignore`；`.env.example` 占位。 | `auto-ledger/` 全目录 | `python -m venv` 后 `pip install -r requirements.txt` 成功；`pytest` 可启动（0 用例） |
| 0.3 | 约定运行环境：开发在 Windows（Python 3.13.14、Node 22），部署按 Linux；代码使用 `pathlib`、所有时间显式 `Asia/Shanghai`，不写死盘符路径。 | `backend/app/config.py`（占位）、`deploy/.env.example` | 配置文件读取 `DATA_DIR`/`TZ` 等环境变量；缺必填项启动即报错 |
| 0.4 | 建立 PRD 与实现的双向追踪表（简易 Markdown）：每个接口 / 表 / 规则对应到模块与测试。 | `auto-ledger/docs/traceability.md` | M1–M3 每完成一步就勾选；评审时无“无出处字段” |

> 说明：0.1 的补丁需 Q1 确认后执行；0.2 仅建目录与依赖文件，不写业务代码。

---

### 阶段 1：M1 数据层与规则引擎

| 步骤 | 内容 | 涉及文件 / 模块 | 预期结果（验收方式） |
| --- | --- | --- | --- |
| 1.1 | SQLite 连接封装：每次连接执行 `PRAGMA foreign_keys=ON`、`journal_mode=WAL`、`busy_timeout=5000`；迁移执行器按 `schema_migrations` 顺序执行未应用 SQL；DB 文件权限 600。 | `app/db.py`、`app/migrations/001_init.sql` | 新库初始化后表集合与 PRD §7.2 一致（`schema_migrations` + 11 张业务表）；重复启动迁移不重复执行；外键约束生效（非法 `tx_type×direction` 被 CHECK 拒绝） |
| 1.2 | 种子数据：分类（含 `other`）、默认设置、`payee_mappings` 初始映射、`settings` 默认值。 | `app/migrations/001_init.sql`（§7.3） | 查询分类数/设置键与 PRD 种子一致；`category_code NOT NULL` 约束存在 |
| 1.3 | 规则文件与加载器：YAML schema 校验（字段、`priority`、`exclude`、L2 时段必须无缝覆盖 24h）；按 mtime 热加载；校验失败保留旧配置并写错误日志。 | `app/rules.yaml`、`app/rules_loader.py` | 合法样例加载成功；篡改/缺字段后旧规则仍生效；热更新后新规则生效；单测覆盖 |
| 1.4 | 脱敏与截断：完整卡号仅保留后 4 位、验证码打码、`raw_text` 截断 4096；日志过滤器屏蔽 `raw_text`、密码、API Key。 | `app/sanitizer.py` | 单测：各正则用例通过；捕获日志断言不出现原文/密钥 |
| 1.5 | **分类引擎**：`biz_date=(pay_time−4h).date()`；`tx_type_rules` 优先；再 L0（`priority` 升序、同优先级关键词长度降序、`exclude` 排除）→ L1（`payee_mappings`）→ L2 六段全天候 → L3 `other`；正餐 `sub_tag`；`is_low_confidence` 标记；48h 内 incoming 的 AA 候选（`split_in`/`transfer` 占位）；`tx_type×direction` 合法性。 | `app/classifier.py` | 覆盖 PRD §11.2 第 1–5 项与第 3 项全部边界（`03:59:59/04:00:00`、六段起止秒、金额端点）；冲突关键词按优先级得预期结果 |
| 1.6 | **账单业务服务**：去重（`external_txn_id` 幂等、`source_bill_id` upsert、无单号 10 秒同渠道同额仅标 `possible_duplicate_of` 不丢弃）；`bill_events` 写入；手动锁定字段规则。 | `app/services.py`（账单部分） | 单测：重复来源不新增；10 秒边界两笔均保留且第二笔关联第一笔；`bill_events` 事件类型符合 §12.3 |
| 1.7 | **统计与预算公式**：净支出与 `tx_type` 口径；`by_cost_type` / `by_category` / `small_freq_summary`（≤3000 分且 `expense`）；餐次聚合；`budget_status` 安全线（含周期弹性预留与 `max(0,·)`）、`warning_level`、观察模式默认与首月/次月切换逻辑（函数层）。 | `app/services.py`（统计/预算部分） | 单测：`rigid+elastic+invest == net_expense == Σby_category`；跨月退款/冲抵归因正确；无预算 `has_budget=false`；观察模式 `warning_level=normal` |
| 1.8 | 测试套件：`test_classifier.py`、`test_budget_stats.py`、`conftest.py`（内存/临时库 fixture）。 | `backend/tests/` | `pytest tests/test_classifier.py tests/test_budget_stats.py` 全通过 |

---

### 阶段 2：M2 备份同步、解析、调度与告警

| 步骤 | 内容 | 涉及文件 / 模块 | 预期结果（验收方式） |
| --- | --- | --- | --- |
| 2.1 | **测试夹具**：脚本生成与 4.0.1 同构的备份包（zip 含 `auto.index`、`settings.xml`、`auto.db`；`auto.db` 按 `BillInfoModel` 建表），覆盖：微信/支付宝/银行短信来源、多种 `currency` 形态、其他账本、`state=Wait2Edit`、非 CNY、金额/时间非法行、同额短间隔、多币种等。 | `backend/tests/fixtures/make_pk.py` | 生成 `.pk`；`auto.index.version=202`、`packageName=net.ankio.auto`；可重复生成 |
| 2.2 | **WebDAV 客户端**：HTTP Basic Auth；`PROPFIND Depth:1` 到 `<webdav_url>/AutoAccounting/`；解析 XML 取 `.pk` 列表，按文件名 13 位时间戳取最新；下载到临时目录并算 SHA-256；超时/重试/错误分类。 | `app/sync_webdav.py` | 对 mock WebDAV 服务通过；XML 命名空间两种常见变体均能解析；无配置/连接失败返回明确错误码 |
| 2.3 | **备份包解析**：校验 zip、`auto.index`（version=202、packageName）；只读 `sqlite3` 打开 `auto.db`；按 §12.2 字段映射；过滤 `bookName`、`currency`（空按 CNY）、`state=Wait2Edit`（计入 `skipped`）、非法行（`skipped_invalid`）；脱敏拼接 `raw_text`。 | `app/backup_parser.py`、`app/sanitizer.py` | 夹具包解析计数符合预期；不修改备份包（只读）；`UNSUPPORTED_BACKUP` 分支触发 |
| 2.4 | **同步流水线**：§4.1 步骤 4–8 全流程；upsert 幂等；CSV 补录回补绑定 `source_bill_id`；写 `sync_runs` / 更新 `sync_state`（含 `last_backup_at`）；同一时刻仅一个同步（重入返回 409/跳过）；清理临时目录。 | `app/services.py`（同步部分）、`app/sync_webdav.py`、`app/backup_parser.py` | 首次同步新增数正确；重复同步新增 0；已软删不复活；锁定单保留人工字段；`sync_runs.status` 为 `success/partial/failed` 与计数一致 |
| 2.5 | **告警与邮件**：每小时评估 `sync_failed_consecutive`、`no_success_overdue`、`backup_file_stale`；`alert_reasons` 数组；同一原因组合 24h 去重；恢复不发邮件；SMTP 环境变量未配齐时只写日志 + 状态标记。 | `app/notifier.py`、`app/scheduler.py`（告警检查） | 单测：三类原因各自触发；24h 内同状态不重发；SMTP 用本地 stub 捕获邮件内容；无凭据不抛异常 |
| 2.6 | **调度器**：`Timezone("Asia/Shanghai")`；04:00 `raw_text` 清理 + 观察模式次月关闭；04:05 周期账单（`day_of_month` 1–31 与 `-1`、错过 >24h 不补记、同分类近似金额去重）；04:10 同步；每小时告警检查。 | `app/scheduler.py` | 单测用可注入时钟：各任务时点正确；周期规则小月/月末/去重/停机不补记；任务异常不终止调度器 |
| 2.7 | 测试：`test_sync_parser.py`、`test_scheduler.py`。 | `backend/tests/` | 全部通过；PRD §11.2 第 6、7、10、13 项覆盖 |

> 风险控制：步骤 2.3 的真机兼容性需用户真机 `.pk` 复核（见 §4 输入清单）；若真包尚不可得，先用夹具验收并把真包复核列为 M5 前置门禁。

---

### 阶段 3：M3 全部 API 与 CSV 对账

| 步骤 | 内容 | 涉及文件 / 模块 | 预期结果（验收方式） |
| --- | --- | --- | --- |
| 3.1 | **应用入口与横切**：FastAPI `main.py`；请求 ID 中间件；统一错误体 `{code, message}` 与错误码（400/401/403/404/409/429/500）；同源 Cookie 会话 + `X-API-Key` 依赖；CORS 不放开；同域托管 `frontend/dist`（存在时）；`/health` 仅 `{"status":"ok"}`；结构化 JSON 日志。 | `app/main.py`、`app/auth.py`、`app/config.py` | 未登录 401、非法 Key 401；错误体格式统一；`/health` 无敏感字段；请求日志含 `request_id` 不含 `raw_text` |
| 3.2 | **路由实现**（按 §8 分组，共 31 个接口）：auth、sync（含 `GET/PUT /settings/webdav`、`POST /sync/webdav`、`POST /sync/upload`、`GET /sync/status`）、bills（列表分页/筛选/`group_meals`/`review_only`、详情、手动 `POST` 任意历史时间、`PATCH` 白名单与锁定规则、`DELETE` 软删、`restore`、`reclassify` 含 `dry_run` diff、`batch_import`）、reconcile、stats（`monthly`、`rules`）、budgets、recurring、categories、export（csv/json）。 | `app/routers/{auth,sync,bills,reconcile,stats,budgets,recurring,categories,export}.py` | 每个接口的请求/响应字段、示例值与 PRD §8 一致；`batch_import`/`reclassify` 幂等；`PATCH is_manual_locked=false` 与其他字段同传返回 400；系统分类改删 403 |
| 3.3 | **CSV 对账**：编码探测（UTF-8 BOM/UTF-8/GBK）；微信/支付宝表头别名与说明行/汇总行跳过；`不计收支` 忽略；`biz_date` 换算；金额转分；按 `(biz_date, amount_cents, direction)` 多重集 Diff 输出 `missing[]` / `extra_in_db[]`；`missing_payload_json` 落库；不限大小流式写临时文件；`source_ref` 生成；多次上传互不影响。 | `app/csv_reconcile.py`、`app/routers/reconcile.py` | 夹具 CSV（微信/支付宝、GBK/BOM）解析正确；重复上传同一文件结果一致；`batch_import` 重复 `source_ref` 只入一次；PRD §11.2 第 11 项通过 |
| 3.4 | **导出**：JSON 全量导出与 CSV（列顺序按 §8.10，UTF-8 BOM，RFC 4180 转义）；仅导出未删除账单（按 PRD 口径）。 | `app/routers/export.py` | 导出列头与顺序一致；CSV 可被 Python `csv` 完整回读；不含服务端密钥/WebDAV 密码 |
| 3.5 | 接口契约测试：**以 PRD 的 JSON 示例为大样**，对每个接口断言状态码与字段集合/类型；覆盖 400/401/403/404/409 场景。 | `backend/tests/test_api_contracts.py`、`test_reconcile.py` | 全通过；`docs/traceability.md` 31 个接口全部勾选 |

---

### 阶段 4：M4 PWA 前端

| 步骤 | 内容 | 涉及文件 / 模块 | 预期结果（验收方式） |
| --- | --- | --- | --- |
| 4.1 | 脚手架与设计基线：Vue 3 + Vite + Vue Router + `vite-plugin-pwa`（manifest：name/short_name/theme_color/background_color/icon 192/512/standalone/start_url；最小 SW：仅缓存外壳，API `network-only`）；**仅浅色主题**（白/极浅灰底、深灰黑正文、科技蓝强调色）；统一请求封装（`credentials: same-origin`，不存 API Key）；金额“元↔分”字符串解析工具。 | `frontend/`：`vite.config.ts`、`public/manifest.webmanifest`、`src/api/client.ts`、`src/styles/` | `npm run dev`/`build` 成功；离线仅外壳、API 离线提示；无暗色样式 |
| 4.2 | 登录与全局外壳：`/login`（401 文案、loading、redirect）；顶部栏（月份切换、最后同步时间、`alert_active` 红色横幅跳设置）；底部/侧边导航；全局四态（加载/空/错误/只读降级）；404。 | `src/views/LoginView.vue`、`src/components/AppShell.vue`、`src/stores/` | 未登录访问任意页跳登录；登录后刷新页面会话保持；错误态展示接口 `message` 并可重试 |
| 4.3 | 首页看板：4 张体感卡、三色构成条、图例跳转、非当前月/无预算/观察模式/`net_expense<=0` 规则。 | `src/views/HomeView.vue`、卡片/构成条组件 | 逐条对照 PRD §9.3 展示规则；数据与 `GET /stats/monthly` 对应 |
| 4.4 | 流水、记一笔、抽检：流水列表餐次折叠（仅 `meal`，展开 `items[]`）、筛选、微调表单、删除二次确认与关联提示、恢复；记一笔/历史补录（任意日期时间、`biz_date` 预览、`tx_type×direction` 联动、非 expense 锁 `other`）；抽检页三种动作（确认 / 修改并确认 / 标记重复并删除）与计数。 | `src/views/BillsView.vue`、`NewBillView.vue`、`ReviewView.vue`、编辑弹层组件 | PRD §9.2 第 3–5 行交互全部可走通；抽检操作后列表移除并刷新计数 |
| 4.5 | 分类管理、CSV 对账、设置：分类列表系统只读/自定义增改停用（409 重名提示）；对账上传进度、结果统计、勾选 `missing[]` 补录；设置页预算（元↔分、观察模式开关）、周期账单 CRUD（`day_of_month` 1–31 或 `-1`）、WebDAV 配置（密码留空不改）、两档告警阈值、立即同步按钮（防重复点击、结果逐项）、导出 CSV/JSON。 | `src/views/CategoriesView.vue`、`ReconcileView.vue`、`SettingsView.vue` | 九模块清单全部落地；设置页文案与 PRD 更新后的阈值一致 |
| 4.6 | 构建与联调验收：本地起后端（临时库 + 夹具数据），按“登录→看板→流水微调→记一笔→抽检→分类→对账→设置/同步/导出”全链路手工走查；核对浅色主题与移动端窄屏可用性。 | `frontend/dist`、`docs/manual-check.md` | `npm run build` 产出可被后端托管；走查清单全部打勾；浏览器无控制台报错、无 401 循环 |

---

### 阶段 5：M5 部署、真机联调与试点

| 步骤 | 内容 | 涉及文件 / 模块 | 预期结果（验收方式） |
| --- | --- | --- | --- |
| 5.1 | 部署物：Nginx 配置（同源静态 + 反代 `/api/`、`/health`；`limit_req`；`/api/v1/reconcile/csv` 关闭 `client_max_body_size` 限制；HTTPS 自动续期配置说明）；systemd 单元（`TZ=Asia/Shanghai`、`uvicorn --workers 1`）；`.env.example`；运维 README（启停、备份 `ledger.db`、升级迁移、常见故障）。 | `deploy/nginx.conf`、`deploy/ledger.service`、`deploy/.env.example`、`deploy/README.md` | 按 README 可在 Linux 上从零起服务；服务仅 `127.0.0.1` 监听由 Nginx 暴露；重启后迁移/调度正常 |
| 5.2 | 服务器联调（用户服务器已备案）：配置域名、证书、环境变量（`API_KEY`、`SESSION_SECRET`、`APP_ACCESS_PASSWORD_HASH`、SMTP 全套）；`PRAGMA` 与文件权限 600 复核；限流与同源验证。 | 服务器环境、`deploy/` | HTTPS 可访问；未登录 API 401；`/health` 返回 `{"status":"ok"}`；限流生效 |
| 5.3 | 手机真机配置与首轮同步：按 PRD §3.2 配 OCR 模式、Permissions（含悬浮窗、无障碍、通知使用权、短信、自启动、省电无限制、锁定后台）、**开启「全自动记账」**、WebDAV 自动备份并保留 ≥3 份；先在手机产生若干笔真实消费，打开并退出 App 触发备份；在 PWA 点「立即同步」；再用真机 `.pk` 走一次 `POST /sync/upload`。 | 手机 + PWA 设置页 | 真机备份包被成功解析：微信/支付宝/银行短信笔数与实际一致；无漏抓/错抓（或差异可解释）；重复同步 0 新增；打码/原文入库正确 |
| 5.4 | 告警与故障演练：临时改错 WebDAV 密码触发连续失败邮件；停拉备份或调小 `backup_stale_threshold_hours` 测备份过期邮件；恢复后确认 `alert_active=false` 且不发恢复邮件；演练后改回正常配置。 | PWA 设置页、邮箱 | 按预期收到邮件（24h 去重生效）；PWA 横幅随状态出现/消失 |
| 5.5 | **试点验收（≥ 1 个完整自然月）**：每周做周度抽检（目标改错率 < 10%）；月末按需上传微信/支付宝 CSV 对账（差异率 < 0.5%）；同步按方案 A 节奏（按需打开同步），记录每次同步结果与备份时间；统计查询 P95 < 300ms。 | 运行数据、验收记录 | 达成 PRD §10.6 各指标；记录遗留问题与优化项（如是否后续评估自动任务触发备份） |

---

## 3. 待确认项（确认后才开始执行）

| 编号 | 待确认事项 | 建议选项 | 影响 |
| --- | --- | --- | --- |
| Q1 | **告警阈值拆分**：方案 A 不要求每天开 App，若沿用单一 40h 阈值，会天天催邮件。建议拆为：`alert_threshold_hours`（同步失败/从未成功，36–48，默认 40，可配）+ `backup_stale_threshold_hours`（手机备份过期，24–720，默认 **168**，可配）；`/sync/status` 、`/settings/webdav`、设置页、种子数据、测试同步调整。 | 拆分，默认 40h / 168h（7 天） | 阶段 0.1 补丁与后续字段/接口/测试 |
| Q2 | **代码目录**：在 `E:\project\Account-Book\auto-ledger\` 下新建 `backend/`、`frontend/`、`deploy/`（与现有 `AutoAccounting-*`、`AutoRule-*` 源码目录隔离），是否符合预期？ | 新建 `auto-ledger/`；如希望直接放 `Account-Book/backend` 也可 | 全部文件路径 |
| Q3 | **真实备份包**：M2 要真机 `.pk` 才能算通过；目前工作区没有真实 `.pk`。是否可在开工后由你从手机 WebDAV 导出一个发我（或放入工作区）？在拿到前我用同构夹具开发并验收大部分逻辑。 | M2 先用夹具，真包在 M2 末/M5 前复核 | M2 退出时间与真实兼容性 |
| Q4 | **部署信息（M5 前提供即可）**：服务器 SSH/域名、WebDAV 地址与账号、`bookName`（默认账本）、SMTP 服务商/授权码、PWA 访问口令。 | 可先开工，M5 前给齐 | M5 联调 |
| Q5 | 是否需要初始化 git 仓库与提交规范（如每里程碑一提交）？ | 建议仅本地 git 记录，不自动 push 远端 | 版本管理 |

---

## 4. 风险与注意事项

| 编号 | 风险 / 注意点 | 影响 | 预防与应对 |
| --- | --- | --- | --- |
| R1 | **HyperOS 后台杀进程**导致抓取断开 | 漏账，且无提示 | 配齐自启动/省电无限制/锁定后台/通知使用权等权限；以周度抽检、月末 CSV 对账、同步横幅兜底发现；试点期观察 |
| R2 | **方案 A 天然非实时**：不打开 App 就不同步 | PWA 数据滞后 | 已按方案 A 约定；PWA 明示“最后同步时间/备份包时间”；备份过期阈值 168h 邮件提醒；后续若需更自动，再评估 B（自动任务）或 C（二开） |
| R3 | **真机备份包与解析假设不符**（字段/枚举/zip 结构差异） | M2 解析失败 | 解析器做容错与明确错误码；拿到真包即跑回归；保留 `sync/upload` 手动路径 |
| R4 | **OCR 模式覆盖率不确定**（微信/支付宝页面变化、应用锁） | 漏抓 | CSV 对账兜底；必要时关闭“隐藏通知内容”；后续可评估 LSPatch（不本次交付） |
| R5 | **WebDAV 服务端实现差异**（PROPFIND XML 命名空间、href 编码、路径大小写） | 列目录失败 | 解析器兼容常见命名空间；用真实 WebDAV 联调；失败时可用手动上传 `.pk` 兜底 |
| R6 | **CSV 导出格式变化**（表头/编码/列名差异） | 对账解析失败 | 表头别名匹配 + 编码探测；单元测试覆盖微信/支付宝；失败 400 给出可读原因 |
| R7 | **APScheduler 多 worker 重复执行** | 周期账单/告警重复 | 固定 `uvicorn --workers 1`；周期入账加唯一键/防双计；任务内单飞锁 |
| R8 | **时区/日期误算** | 切日、预算、对账错位 | 全链路 `Asia/Shanghai`；所有 `biz_date` 用统一函数；单测覆盖 03:59:59/04:00:00 与跨月/年 |
| R9 | **隐私**：`raw_text` 含交易原文、日志/导出泄露 | 隐私风险 | 入库前脱敏；日志过滤器单测；导出不连服务端密钥；`raw_text` 默认 90 天清理 |
| R10 | **Windows 开发 / Linux 部署差异**（路径、TZ、权限、文件换行） | 部署故障 | 用 `pathlib`、不写死路径；`deploy/README.md` 写清环境变量；在 Linux 上做一次从零部署复验 |
| R11 | **SMTP 未就绪** | 告警只能日志/横幅 | 未配置时降级可用；M5 提供 SMTP 后做真实邮件演练（5.4） |
| R12 | **试点周期 ≥ 1 个完整自然月不可压缩** | 上线验收周期长 | 功能开发完成即开始试点并行做修 bug；提前准备测试账号/真实消费记录产生的节奏 |
| R13 | **手工补录/CSV 回补造成重复** | 账目重复 | 依据 PRD 的 `source_ref` 幂等 + 回补绑定 `source_bill_id`；单测固定这些场景 |
| R14 | **范围蔓延**：不要顺手加暗色模式、微信通知、多用户、云同步等 | 偏离范围 | 以 PRD §1.3 非目标为准；新增需求另记待办，不纳入本次 |

---

## 5. 需要你确认后我才会动的 4 件事（复述）

1. 选择 Q1：是否同意拆分为 `alert_threshold_hours=40`（36–48）+ `backup_stale_threshold_hours=168`（24–720）。
2. 选择 Q2：代码是否放 `E:\project\Account-Book\auto-ledger\`。
3. Q3/Q4 材料可稍后给，不影响开工；但至少在 M2 末前给一个真机 `.pk`、M5 前给服务器与 SMTP 信息。
4. 回复“确认开始”后，我按 **阶段 0 → 阶段 1（M1）** 顺序执行，每完成一个阶段向你汇报结果与测试输出。
