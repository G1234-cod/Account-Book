# Account-Book · 个人无感自动记账系统

不改 `AutoAccounting` 源码的个人自动记账方案：手机端（小米 HyperOS，免 Root，OCR 模式）用 `AutoAccounting 4.0.1` 静默采集并自动备份到 WebDAV；服务端定时/手动拉取 `.pk` 备份包，解析入 SQLite，由 `rules.yaml` 规则引擎统一判定 `tx_type`、分类、预算与统计；前端为同源部署的极简 Vue 3 PWA（**仅浅色主题**）。

- 需求与契约全文：[`docs/PRD-v3.0.md`](docs/PRD-v3.0.md)
- 实施方案与步骤：[`docs/plan-A.md`](docs/plan-A.md)
- 需求—实现—测试追踪：[`docs/traceability.md`](docs/traceability.md)
- 部署手册：[`deploy/README.md`](deploy/README.md)

## 方案 A（已确认）

- 同步节奏：**不要求每天打开 App**。看账 / 周度抽检 / 月末复盘前，打开一次 `AutoAccounting` 再退出到后台触发 WebDAV 备份，然后在 PWA 点「立即同步」或等次日 04:10 定时拉取。
- 手机端必须开启「全自动记账」（`autoRecordBill=true`）：抓取即静默入本地库，不弹逐笔确认框（出厂默认会逐笔弹编辑对话框，取消即删单）。默认仅一条自动消失的 Toast，可在手机端关闭。
- 告警仅邮件（唯一外部通道），阈值拆两档：
  - `alert_threshold_hours`：同步失败 / 长时间未成功拉取，默认 **40h**（可配 36–48）；
  - `backup_stale_threshold_hours`：手机备份包过期，默认 **168h**（可配 24–720）。

## 功能概览

- **同步与解析**：WebDAV `PROPFIND` 取最新 `.pk` / 手动上传 `.pk`；校验 `auto.index`（`version=202`、`packageName=net.ankio.auto`）；只读解析 `auto.db` 的 `BillInfoModel`；`(channel, source_bill_id)` 幂等；过滤 `Wait2Edit`、非 CNY、其他账本、非法行；脱敏（卡号仅后 4 位、验证码打码）。
- **规则引擎**（后端唯一权威，`backend/app/rules.yaml` 热加载，校验失败保留旧配置）：`tx_type_rules` → 同步结构提示 / 默认分支（48h AA 候选）→ L0 关键词（`priority`/`exclude`）→ L1 收款人映射 → L2 全天候六段时间金额兜底 → L3 `other` 兜底。
- **统计口径**：`biz_date = (pay_time − 4h).date()`（`Asia/Shanghai`）；`rigid + elastic + invest == net_expense == Σ by_category`；跨月退款计入发生月并按原单归因；预算、观察模式、今日安全线、周期账单防双计。
- **接口**：31 个 FastAPI 端点，统一 `{code, message}` 错误体，PWA 同源 Cookie 登录 + `X-API-Key`，见 PRD §8。
- **CSV 对账**：微信 / 支付宝 CSV（UTF-8 BOM / GBK 自动探测），多重集 Diff（漏记 + 多记），可重复上传，勾选漏记后批次补录，`source_ref` 幂等。
- **PWA**：登录、首页 4 卡 + 三色构成条、流水（餐次折叠/微调/删除恢复）、记一笔/历史补录、周度抽检、分类管理、CSV 对账、预算与设置、CSV/JSON 导出；`manifest.webmanifest` + 最小 Service Worker（仅缓存外壳，API `network-only`）。

## 技术栈

- 后端：Python 3.11+（本机 3.13 验证）、FastAPI、uvicorn（**固定 `--workers 1`**）、APScheduler、SQLite（WAL、`foreign_keys=ON`、`busy_timeout=5000`）、PyYAML、httpx、argon2-cffi（兼容 bcrypt 哈希）。
- 前端：Vue 3 + Vue Router + Vite，手写 manifest / Service Worker，无 UI 框架、无暗色模式。
- 测试：pytest，共 61 个用例（分类、预算统计、同步解析、调度、CSV 对账、31 接口契约）。

## 目录结构

```
Account-Book/
├── README.md
├── .gitignore                      # 排除参考资料、服务器信息、运行时数据与构建产物
├── docs/
│   ├── PRD-v3.0.md                 # 定稿需求（含方案 A 补丁）
│   ├── plan-A.md                   # 执行计划清单
│   ├── traceability.md             # 需求—模块—测试追踪表
│   └── archive/                    # 旧版 PRD 与评审稿
├── backend/
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py                 # FastAPI 入口、错误处理、请求日志、同源静态托管
│   │   ├── config.py               # 环境变量、时区/业务日工具
│   │   ├── db.py                   # 连接 PRAGMA、迁移执行
│   │   ├── auth.py                 # 会话 Cookie（HMAC 签名）+ API Key
│   │   ├── migrations/001_init.sql # 完整 DDL + 种子数据
│   │   ├── rules.yaml              # 分类/类型规则
│   │   ├── rules_loader.py         # 校验 + mtime 热加载（失败保留旧配置）
│   │   ├── classifier.py           # tx_type 判定 + L0/L1/L2/L3 + 48h AA 候选
│   │   ├── sanitizer.py            # 脱敏与截断
│   │   ├── services.py             # 账单 CRUD/去重/统计/预算/周期/餐次折叠
│   │   ├── sync_webdav.py          # WebDAV PROPFIND/下载
│   │   ├── backup_parser.py        # .pk 解压校验 + auto.db 映射
│   │   ├── sync_service.py         # 同步流水线、sync_runs/state、告警状态
│   │   ├── csv_reconcile.py        # CSV 解析、Diff、batch_import
│   │   ├── notifier.py             # 邮件告警 + 24h 去重
│   │   ├── scheduler.py            # 04:00 清理/观察模式；04:05 周期；04:10 同步；每小时告警
│   │   └── routers/                # 9 个路由文件：auth/sync/bills/reconcile/stats/budgets/recurring/categories/export
│   └── tests/
│       ├── conftest.py             # 临时数据库 + 登录客户端夹具
│       ├── fixtures/make_pk.py     # 生成与 4.0.1 同构的 .pk 备份包
│       ├── test_classifier.py / test_budget_stats.py
│       ├── test_sync_parser.py / test_scheduler.py
│       ├── test_reconcile.py / test_api_contracts.py
│       └── helpers.py
├── frontend/
│   ├── package.json / vite.config.js / index.html
│   ├── public/ (manifest.webmanifest, sw.js, icons/)
│   └── src/ (api.js, store.js, utils.js, router.js, App.vue, styles.css, components/, views/)
└── deploy/
    ├── nginx.conf / ledger.service / .env.example / README.md
```

> 工作区里原有的 `AutoAccounting-4.0.1-*`、`AutoRule-0.0.6`、`app-release-signed.apk`、`服务器.txt` 等只作本地参考，**不进 git**（见 `.gitignore`）。

## 快速开始（开发）

前置：Python 3.11+、Node 20+。以下命令在仓库根目录执行（Windows Git Bash 与 Linux 通用，注意 `.venv` 路径差异）。

```bash
# 1) 后端虚拟环境与依赖
python -m venv .venv
.venv/Scripts/python -m pip install -r backend/requirements.txt   # Linux: .venv/bin/python

# 2) 生成环境变量并写入 .env（不要提交）
cp deploy/.env.example .env
# 编辑 .env：至少设置 API_KEY、SESSION_SECRET（≥32 字节）与 APP_ACCESS_PASSWORD_HASH
# 生成口令哈希：
#   .venv/Scripts/python -c "from argon2 import PasswordHasher; print(PasswordHasher().hash('你的访问口令'))"
# 注意：本地 http 调试时在 .env 中加 COOKIE_SECURE=false；.env 里的哈希请用单引号包裹，避免 shell 展开 $
set -a && source .env && set +a

# 3) 启动后端（在 backend 目录下，固定单 worker）
cd backend && ../.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 4) 另开终端启动前端开发服务器（/api、/health 代理到 127.0.0.1:8000）
cd frontend && npm install && npm run dev
# 浏览器打开 http://localhost:5173
```

生产构建与静态托管：

```bash
cd frontend && npm run build     # 输出 frontend/dist，后端会自动同源托管
```

（若后端启动时 `frontend/dist` 尚不存在，可先构建或重启后端让静态目录生效。）

## 测试

```bash
.venv/Scripts/python -m pytest backend/tests -q
# 61 passed
```

覆盖点：`biz_date` 边界、L0 冲突与排除、L2 六段起止与金额端点、`tx_type × direction` 表级约束与方向过滤、AA 48h 候选、去重（幂等/10 秒疑似重复不丢弃/锁定与已删不复活）、三色恒等与跨月退款归因、预算/安全线/观察模式、周期账单（月末/31 日/防双计/错过不补）、CSV（微信/支付宝、GBK/BOM、多重集 Diff、重复上传、批次补录幂等）、WebDAV 模拟、邮件告警去重与恢复不发信、规则热加载回退、31 个接口状态码与字段。

## 安全与隐私

- 所有密钥只放服务端环境变量：`API_KEY`、`SESSION_SECRET`、`APP_ACCESS_PASSWORD_HASH`、`SMTP_*`、`ALERT_EMAIL_TO`；`webdav_password` 存 SQLite `settings` 表，接口不回显；前端不持有 API Key。
- 入库前脱敏：完整卡号仅保留后 4 位、验证码替换为 `******`；`raw_text` 默认保留 90 天后清空；访问日志只记录请求元信息，不含 `raw_text` / 口令 / Cookie。
- 同源部署，不启用 CORS；`/health` 仅返回 `{"status":"ok"}`；`backend/data/ledger.db` 文件权限 600。
- **不提交** `服务器.txt`、`.env` 与任何真实账号信息；仓库中的域名、密码、SMTP 均为占位示例。

## 已知边界

- 方案 A 为非实时同步，数据新鲜度取决于你何时打开并退出 `AutoAccounting` 触发备份；PWA 顶部显示最后同步/备份时间，备份超过阈值发邮件提醒。
- 不做异机容灾/云备份；只依赖 `backend/data/ledger.db` 与导出接口。
- 外部告警仅邮件；不做微信/Webhook/短信/推送。
- 仅浅色主题（刻意不做暗色模式，保证投影/日光下可读）。
- 真机 `.pk` 兼容性需在部署阶段用真实备份包复核（M5 门禁）；其余逻辑已用同构夹具覆盖。
- 本仓库为个人项目，未声明开源许可证；`AutoAccounting`、`AutoRule` 等第三方项目源码不包含在本仓库中。
