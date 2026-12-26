# 个人无感自动记账系统 — 完整需求与二开规格文档（PRD v2.2）

> **文档状态**：最终定稿（可直接交付 WorkBuddy 开发）
>
> **核心策略**：**不重复造轮子**——复用开源 Android 采集插件 + 轻量自建/二开胶水后端（FastAPI + SQLite）+ 极简 PWA 看板
>
> **目标平台**：小米安卓（澎湃 OS / MIUI）｜服务端（阿里云 2C2G Ubuntu + Nginx + HTTPS）｜展示端（Vue 3 PWA）
>
> **核心原则**：乐观自动入账（5 秒无操作/划掉即默认正确）、纯本地规则驱动（V1.0 零 API 成本）、原子存储 + 餐次聚合、可逆重算 + 月末 CSV 防漏对账

## 1. 开源项目复用与二开边界（关键架构决策）

为了避免从零写 Android 保活、无障碍读取和正则表达式提取，V1.0 采用 **“开源底座 + 极简自研胶水层”** 架构：

### 1.1 选型清单与角色分工

| **组件角色**               | **选用开源项目 / 方案**                                      | **复用方式**                                                 | **为什么选它 / 不选它**                                      |
| -------------------------- | ------------------------------------------------------------ | ------------------------------------------------------------ | ------------------------------------------------------------ |
| **Android 采集端（主力）** | **[AutoAccountingOrg/AutoAccounting](https://github.com/AutoAccountingOrg/AutoAccounting)** | **直接安装 + 配置规则 & Webhook**（不改 Android 源码、不重新编译 APK） | 已解决小米通知监听、无障碍节点读取、Shizuku 防掉权限和支付界面识别；自研 Android 保活成本占 70% 以上，直接复用最省事。 |
| **采集端规则参考**         | **[Auto-Accounting/AutoRule](https://github.com/Auto-Accounting/AutoRule)** | **按需借鉴/微调正则规则**                                    | 直接复用社区维护好的微信、支付宝、美团、银行短信提取规则，减少自己写正则踩坑。 |
| **账本后端（核心二开）**   | **自建极简 FastAPI + SQLite**（仅 ~400 行 Python）           | **新建轻量服务**                                             | 开源全栈记账项目（如 `ezbookkeeping`）虽完整，但要改它的「04:00 切日 + 早中晚自动折叠 + 四级规则 + 周度抽检 + 观察模式」比自己写一个极简 FastAPI 服务更重。 |
| **备选：现成展示端**       | **[mayswind/ezbookkeeping](https://github.com/mayswind/ezbookkeeping)** | **可选对比方案**（Docker 一键跑通）                          | 如果前期不想写 `frontend/` PWA，可直接用它看常规图表；但它原生不支持“04:00 切日”和“多笔早饭自动折叠”，最终仍推荐配极简 Vue 3 PWA。 |
| **CSV 规则参考**           | **[Jamyein/beancount-import-auto](https://github.com/Jamyein/beancount-import-auto)** | **仅参考其微信/支付宝 CSV 表头解析逻辑**                     | 用来快速写通月末 `FR-06` 的 CSV 差异对账脚本，避免踩编码（GBK/UTF-8 BOM）和跳过前十几行说明文字的坑。 |

### 1.2 WorkBuddy 开发边界（清晰划分改什么、不改什么）

- **不改代码**：不 clone/编译 `AutoAccounting` Android 源码；不自研定制悬浮窗 UI（直接使用 Android 原生可交互通知 `Action Notification`）。
- **改配置**：在小米手机端配置 `AutoAccounting`（或搭配 `MacroDroid`）的**正则规则 + 通知/无障碍授权 + 弱网重试 Webhook**，指向自己的后端接口 `https://<你的域名>/api/v1/ingest`。
- **要写代码（WorkBuddy 主战场）**：
  1. `backend/`：FastAPI + SQLite（5 张表 + 四级纯本地规则引擎 + 60 秒防重 + 周期账单 Cron + 一键重算 + CSV 对账 Diff）。
  2. `frontend/`：极简 Vue 3 + Vite PWA（首屏 4 张体感卡 + 餐次聚合流水 + 周度抽检入口 + 月末 CSV 上传）。

## 2. 核心痛点与全部考虑点汇总

| **痛点 / 边界场景**                             | **解决方案**                                                 |
| ----------------------------------------------- | ------------------------------------------------------------ |
| **1. 微信/支付宝商家是人名（张\*、王\*）**      | 不强制记饭店名；仅靠 L2「时段 + 金额」把陌生个人码静默归入早/中/晚饭。 |
| **2. 早上买咖啡被误算成早饭**                   | 匹配顺序强制为 **L0 强特征关键词（无视时间） > L1 固定收款人 > L2 时间金额兜底**。 |
| **3. 饭点逛小卖部/便利店被误算成正餐**          | L0 补齐非正餐小店词（`便利店/超市/果蔬/零食/药房`）；L2 猜的记录打 `rule_source = time_guess` 标记供周度抽检。 |
| **4. 早饭分多次小额付款（包子+豆浆+饼）**       | **底层按笔原子存储，展示层按 `meal_date + sub_tag` 自动折叠**为 `早餐 ¥13.00（3 笔）`，点击可展开单笔微调。 |
| **5. 美团同时包含吃饭和娱乐**                   | 优先抓美团 App 通知/页面关键词（外卖 vs 猫眼/KTV/酒店/门票）；抓不到时按饭点合理金额默认餐饮，其余标低置信度给默认项+备选项。 |
| **6. 同学代付饭钱 / AA 垫付 / 退款 / 内部转账** | 引入 `tx_type`：`expense`（代付转钱计支出）、`split_in`/`refund`（负数冲抵原分类）、`transfer`（卡转零钱通、还花呗、**给家里固定转账**均不计入）。 |
| **7. 计算机/AI 与服务器开销混进日用购物**       | 独立 `ai_infra` 分类（`cost_type = invest`），与刚性（`rigid`）、弹性（`elastic`）三足鼎立展示。 |
| **8. 跨零点消费（如 00:30 买夜宵/打车）**       | 统一按 **每日凌晨 `04:00` 切日**，`00:00–03:59` 的 `meal_date` 归属前一天。 |
| **9. 弹窗烦人、不想每笔点确认**                 | **乐观默认入账**：Android 原生微缩通知显示 5 秒倒计时，**满 5 秒不理会 或 左右划掉** 均默认选项入账；不确定单给 1 个默认高亮项 + 2 个快捷按钮。 |
| **10. 不需要大模型、担心手机内存占用**          | 采集走「通知监听（~5–15MB）+ 无障碍文字树（~20–50MB）+ 正则」，日常不用 OCR、不用 LLM，**V1.0 零 API 费用**。 |
| **11. 食堂/地铁弱网丢单**                       | 手机端采集工具开启/编写本地重试队列，断网先落盘、联网后补发；后端用 60 秒 `dedup_hash` 保证幂等不重复。 |
| **12. 免密扣款/订阅制自动续费漏抓**             | 增加银行扣款短信/微信服务通知监听 + 后端 `recurring_rules` 周期账单 Cron 自动入账。 |
| **13. 长期跑下来可能漏单失真**                  | 保留月末 CSV 差异对账接口（`POST /api/v1/reconcile/csv`），仅筛选“CSV 里有但库里没有”的疑似漏单，勾选补录。 |
| **14. 首月没数据、拍脑袋设预算导致焦虑**        | 启用首月 **「观察模式」**（`observation_mode = 1`），通知只显示 `今日已花 ¥XX`，不弹超支红字警示。 |
| **15. 规则改了想重算历史数据**                  | `bills` 完整保留 `raw_text` 与 `raw_payee`，支持 `POST /api/v1/reclassify` 一键重算（自动跳过手工锁定 `is_manual_locked = 1` 的记录）。 |
| **16. 超市混买多类商品（拆单）**                | V1.0 明确**不做拆单**，整笔归入占比最大分类，避免复杂度暴增。 |

## 3. 核心业务规则与统计口径

### 3.1 交易类型（`tx_type`）与统计公式

| **tx_type** | **中文含义**                             | **是否计入支出** | **计算方式**     |
| ----------- | ---------------------------------------- | ---------------- | ---------------- |
| `expense`   | 正常支出（含同学代付后我转钱给他）       | 是               | `+ amount_cents` |
| `split_in`  | AA 回款 / 报销                           | 冲抵原分类       | `- amount_cents` |
| `refund`    | 退款                                     | 冲抵原分类       | `- amount_cents` |
| `transfer`  | 内部转账 / 还信用卡 / **给家里固定转账** | 否               | 不计入个人消费   |
| `lend`      | 借出 / 帮人代垫                          | 否               | 计入待收回债权   |
| `repay`     | 收回借款                                 | 否               | 冲抵待收回债权   |
| `income`    | 真实收入（工资/兼职/奖金）               | 否（单列）       | `+ income`       |

> **核心计算公式**：
>
> - `月度净支出` = `SUM(expense) - SUM(split_in) - SUM(refund)`
> - `刚性底线支出` = `cost_type = 'rigid'` 的净支出
> - `AI 与技术投入` = `cost_type = 'invest'` 的净支出
> - `弹性净支出` = `cost_type = 'elastic'` 的净支出
> - `本月弹性剩余预算` = `total_elastic_limit_cents - 弹性净支出`
> - `今日安全线（日均可用）` = `本月弹性剩余预算 / 本月剩余天数（含今天）`

### 3.2 分类字典（三维度分层）

| **code**    | **名称**      | **cost_type** | **sub_tag / 范围**                                           |
| ----------- | ------------- | ------------- | ------------------------------------------------------------ |
| `meal`      | 正餐饮食      | `rigid`       | `breakfast` / `lunch` / `dinner`（食堂、普通外卖、同学代付饭钱） |
| `housing`   | 居住固定      | `rigid`       | 房租、水电网、话费、必要基础会员                             |
| `transport` | 交通出行      | `rigid`       | 地铁公交、通勤打车、火车票、骑行                             |
| `medical`   | 医疗健康      | `rigid`       | 买药、看病、体检                                             |
| `ai_infra`  | AI 与技术设施 | `invest`      | 云服务器、域名、API Token 充值、AI 订阅、开发工具            |
| `snack`     | 零食饮品      | `elastic`     | 奶茶、咖啡、夜宵、零食（与正餐强制拆离）                     |
| `shopping`  | 日用购物      | `elastic`     | 超市、便利店、日用品、衣服、数码配件                         |
| `social`    | 娱乐社交      | `elastic`     | 聚餐请客、美团娱乐、游戏、电影、运动、人情红包               |
| `learning`  | 学习考试      | `elastic`     | 书籍、课程、报名费                                           |

## 4. 四级纯本地规则引擎（可热配置 `rules.yaml`）

自上而下匹配，命中即停：

1. **L0 强特征关键词（无视时间，`rule_source = 'keyword'`）**：
   - `snack`：`咖啡 / 瑞幸 / 库迪 / 星巴克 / Manner / 奶茶 / 蜜雪 / 霸王茶姬 / 喜茶`
   - `shopping`：`便利店 / 超市 / 百货 / 果蔬 / 零食 / 罗森 / 全家 / 711`
   - `medical`：`药房 / 药店 / 医院 / 诊所`
   - `transport`：`滴滴 / 高德 / 地铁 / 公交 / 12306 / 哈啰 / 美团骑行`
   - `ai_infra`：`阿里云 / 腾讯云 / OpenAI / DeepSeek / Anthropic / Cloudflare / GitHub / SiliconFlow`
   - 美团分流：
     - 含 `外卖 / 到店餐饮 / 美食 / 套餐` → `meal`（再按时段标 `breakfast`/`lunch`/`dinner`）
     - 含 `猫眼 / 电影 / KTV / 足疗 / 门票 / 景区 / 剧本杀 / 酒店` → `social`
2. **L1 固定收款人映射（可选，`rule_source = 'payee_map'`）**：仅存房东、理发店等固定非餐饮对象。
3. **L2 时间 + 金额静默兜底（`rule_source = 'time_guess'`）**：仅限 L0/L1 未命中的陌生个人收款码：
   - `06:00–09:59` 且 `¥1–20` → `meal` (`breakfast`)
   - `10:30–14:30` 且 `¥8–45` → `meal` (`lunch`)
   - `17:00–21:00` 且 `¥8–50` → `meal` (`dinner`)
   - `14:31–16:59` 或 `21:30–03:59` 且 `¥5–35` → `snack`
4. **L3 不确定默认策略（`rule_source = 'default'`, `is_low_confidence = 1`）**：
   - 超出区间、非饭点美团未命中关键词、或 `>= ¥100` 整十/整百大额时，给出最佳默认值并附备选按钮。

## 5. 数据库设计（SQLite 完整 DDL）

SQL

```sql
PRAGMA foreign_keys = ON;

-- 1. 分类字典表
CREATE TABLE IF NOT EXISTS categories (
    code        TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    cost_type   TEXT NOT NULL CHECK (cost_type IN ('rigid', 'elastic', 'invest')),
    sort_order  INTEGER NOT NULL DEFAULT 0,
    is_active   INTEGER NOT NULL DEFAULT 1
);

INSERT OR IGNORE INTO categories (code, name, cost_type, sort_order) VALUES
('meal',      '正餐饮食',     'rigid',   1),
('housing',   '居住固定',     'rigid',   2),
('transport', '交通出行',     'rigid',   3),
('medical',   '医疗健康',     'rigid',   4),
('ai_infra',  'AI与技术设施', 'invest',  5),
('snack',     '零食饮品',     'elastic', 6),
('shopping',  '日用购物',     'elastic', 7),
('social',    '娱乐社交',     'elastic', 8),
('learning',  '学习考试',     'elastic', 9);

-- 2. 账单流水表
CREATE TABLE IF NOT EXISTS bills (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    dedup_hash        TEXT NOT NULL UNIQUE,
    channel           TEXT NOT NULL CHECK (channel IN ('wechat', 'alipay', 'bank_sms', 'manual', 'recurring')),
    source_type       TEXT NOT NULL CHECK (source_type IN ('notification', 'accessibility', 'sms', 'recurring', 'csv_diff', 'manual')),
    direction         TEXT NOT NULL CHECK (direction IN ('out', 'in')),
    tx_type           TEXT NOT NULL DEFAULT 'expense'
                      CHECK (tx_type IN ('expense', 'split_in', 'refund', 'transfer', 'lend', 'repay', 'income')),
    amount_cents      INTEGER NOT NULL CHECK (amount_cents >= 0),
    raw_payee         TEXT DEFAULT '',
    raw_text          TEXT DEFAULT '',
    category_code     TEXT REFERENCES categories(code),
    sub_tag           TEXT DEFAULT '',           -- breakfast / lunch / dinner
    meal_date         TEXT NOT NULL,             -- 业务日期 YYYY-MM-DD (04:00 切日)
    related_bill_id   INTEGER REFERENCES bills(id),
    rule_source       TEXT NOT NULL DEFAULT 'default'
                      CHECK (rule_source IN ('keyword', 'payee_map', 'time_guess', 'default', 'manual', 'recurring')),
    is_low_confidence INTEGER NOT NULL DEFAULT 0,
    is_manual_locked  INTEGER NOT NULL DEFAULT 0,
    pay_time          TEXT NOT NULL,             -- ISO8601
    note              TEXT DEFAULT '',
    created_at        TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_bills_meal_date ON bills(meal_date);
CREATE INDEX IF NOT EXISTS idx_bills_tx_type ON bills(tx_type);
CREATE INDEX IF NOT EXISTS idx_bills_review ON bills(rule_source, is_low_confidence);

-- 3. 月度预算表
CREATE TABLE IF NOT EXISTS budgets (
    month                      TEXT PRIMARY KEY, -- YYYY-MM
    total_elastic_limit_cents  INTEGER NOT NULL DEFAULT 0,
    observation_mode           INTEGER NOT NULL DEFAULT 1, -- 1=首月观察模式
    updated_at                 TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 4. 周期账单规则表
CREATE TABLE IF NOT EXISTS recurring_rules (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL,
    amount_cents    INTEGER NOT NULL CHECK (amount_cents >= 0),
    category_code   TEXT NOT NULL REFERENCES categories(code),
    day_of_month    INTEGER NOT NULL CHECK (day_of_month BETWEEN 1 AND 28),
    is_active       INTEGER NOT NULL DEFAULT 1,
    last_run_month  TEXT DEFAULT ''              -- YYYY-MM
);

-- 5. 固定收款人映射表（可选）
CREATE TABLE IF NOT EXISTS payee_mappings (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    channel           TEXT DEFAULT '',
    raw_payee         TEXT NOT NULL,
    alias             TEXT NOT NULL,
    default_category  TEXT NOT NULL REFERENCES categories(code),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE(channel, raw_payee)
);
```

## 6. 核心 API 契约（FastAPI）

所有业务接口均校验请求头 `X-API-Key: <secret>`（`/health` 除外）；全链路金额统一使用**整数分**。

| **方法与路径**                    | **用途**                | **核心逻辑要点**                                             |
| --------------------------------- | ----------------------- | ------------------------------------------------------------ |
| `POST /api/v1/ingest`             | 接收手机采集端上报      | 60 秒 `md5(channel_direction_amount_minute)` 幂等防重；命中旧记录仅补全空字段；新记录跑四级规则引擎并直接入库，返回 `notification_text` 与最多 3 个 `options[]` 供原生通知展示。 |
| `PATCH /api/v1/bills/{id}`        | 通知快捷按钮 / 人工修正 | 局部更新 `tx_type`、`category_code`、`sub_tag`、`note`、`related_bill_id`，同时自动置 `is_manual_locked = 1`。 |
| `GET /api/v1/bills`               | 查询流水与聚合餐次      | 支持 `?month=YYYY-MM&group_meals=true&review_only=false`。`group_meals=true` 时按 `(meal_date, category_code, sub_tag)` 折叠多笔 `meal` 并附 `items[]`；`review_only=true` 用于周度抽检。 |
| `GET /api/v1/stats/monthly`       | 月度复盘看板数据        | 返回 `net_expense_cents`、`by_cost_type`（`rigid/elastic/invest`）、`by_category[]`、`budget_status`（含观察模式标识与今日安全线）、`small_freq_summary`（`< ¥30` 笔数与总额）。 |
| `POST /api/v1/reclassify`         | 一键重算历史账单        | 支持 `{ "month": "YYYY-MM", "dry_run": true/false }`，重跑四级规则引擎，**跳过 `is_manual_locked = 1`**。 |
| `POST /api/v1/reconcile/csv`      | 月末 CSV 差异对账       | 上传微信/支付宝 CSV（参考 `beancount-import-auto` 解析 GBK/UTF-8 表头），按 `(日期, 金额分, 方向)` 与库对比，返回疑似漏单列表。 |
| `POST /api/v1/bills/batch_import` | 确认补录漏单            | 接收勾选后的漏单数组，以 `source_type = 'csv_diff'` 批量写入。 |
| `GET/PUT /api/v1/budgets/{month}` | 观察模式与预算配置      | 设置 `observation_mode` 和 `total_elastic_limit_cents`。     |
| `CRUD /api/v1/recurring`          | 周期账单规则管理        | 配合 APScheduler 每日扫描自动入账（如房租、云服务器包月）。  |

## 7. 小米端采集配置清单（AutoAccounting / MacroDroid）

1. **安装与权限**：安装 `AutoAccounting`（建议配合 `Shizuku` 授权防止无障碍掉线），参照 `Auto-Accounting/AutoRule` 导入微信、支付宝、美团、银行短信提取规则。
2. **小米澎湃 OS / MIUI 防杀后台 5 项必改**：
   - 允许 **后台弹出界面**
   - 开启 **自启动**
   - 省电策略改为 **无限制**，并在多任务界面下拉 **锁定**
   - 开启 **通知读取权限**（若开了微信/支付宝应用锁，关闭“隐藏通知内容”）
   - 开启 **无障碍服务**（或 Shizuku）
3. **Webhook 对接**：配置上报地址为 `https://<域名>/api/v1/ingest`（带 `X-API-Key` 请求头），开启失败重试/本地队列；通知回调按钮指向 `PATCH /api/v1/bills/{id}`，超时设为 `5000ms`。

## 8. 推荐工程结构与开发顺序（给 WorkBuddy）

```
auto-ledger/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI 入口、X-API-Key 中间件、CORS
│   │   ├── db.py                # SQLite 连接与初始化 DDL
│   │   ├── classifier.py        # 04:00 切日 + 四级规则引擎（读取 rules.yaml）
│   │   ├── rules.yaml           # 可热改关键词与时段金额配置
│   │   ├── scheduler.py         # 周期账单 Cron 任务
│   │   ├── csv_reconcile.py     # 微信/支付宝 CSV 解析与 Diff
│   │   └── routers/             # ingest.py / bills.py / stats.py / admin.py
│   ├── data/ledger.db           # 每日 Cron 自动快照备份（保留 30 天）
│   └── tests/test_classifier.py # 单测：早中晚、咖啡、便利店、美团、04:00切日、防重
├── collector-config/            # 存放 AutoAccounting / MacroDroid 规则 JSON 与 Webhook 模板
└── frontend/                    # Vue 3 + Vite PWA（极简看板）
```

**分阶段执行顺序**：

1. **Stage 1（后端 + 单测）**：先让 WorkBuddy 生成 `backend/` 并跑通 `test_classifier.py` 全部边界用例。
2. **Stage 2（部署联调）**：部署到你的 2C2G Ubuntu 服务器（PM2/Systemd + Nginx 反代 HTTPS），在小米手机上配好 `AutoAccounting` + 5 项防杀后台，实测 3 天真实消费（开启观察模式）。
3. **Stage 3（极简前端 + 月末对账）**：开发 `frontend/` Vue 3 PWA（4 张体感卡 + 餐次折叠列表 + 周度抽检按钮 + CSV 差异上传页）。