# 需求—实现—测试 追踪表（PRD v3.0）

> 说明：文件路径均相对 `backend/`；接口序号按 PRD §8 总览顺序。测试文件位于 `backend/tests/`。

## 1. 数据模型与工程约定（PRD §7 / §10）

| 需求 | 实现 | 测试 |
| --- | --- | --- |
| SQLite 连接级 PRAGMA（`foreign_keys=ON`、`busy_timeout=5000`） | `app/db.py:connect()` | `test_api_contracts.py`、`test_classifier.py::test_direction_constraint_table_check` |
| WAL 初始化、迁移执行器、文件权限 600 | `app/db.py:init_db()` | 所有用例通过临时 `DATA_DIR` 初始化验证 |
| 完整 DDL 11 张业务表 + 种子（§7.2/§7.3） | `app/migrations/001_init.sql` | `conftest.py` 每用例建库；`test_reconcile.py` 等使用约束/索引 |
| 审计事件 `bill_events`（§12.3） | `app/services.py:add_event()` 及各处调用 | `test_budget_stats.py::test_reclassify_dry_run_and_apply`、`test_reconcile.py`、`test_sync_parser.py`、`test_api_contracts.py` |
| 全部金额整数分、`amount_cents > 0` | `services._to_cents`、`classifier`、`csv_reconcile.yuan_to_cents` | `test_api_contracts.py`、`test_reconcile.py` |
| 全链路 `TZ=Asia/Shanghai`、`pay_time` 带 `+08:00` | `app/config.py`（TZ/now/iso/parse_iso/biz_date_of） | `test_classifier.py::test_biz_date_boundaries`、`test_budget_stats.py::test_today_spent_and_biz_date` |
| 规则热加载校验失败保留旧配置 | `app/rules_loader.py` | `test_scheduler.py::test_rules_hot_reload_and_fallback` |

## 2. 规则引擎与业务口径（PRD §4 / §5 / §6）

| 需求 | 实现 | 测试 |
| --- | --- | --- |
| `biz_date=(pay_time−4h).date()` 统一口径 | `config.biz_date_of` + 所有写入点 | `test_classifier.py`、`test_budget_stats.py` |
| `tx_type_rules`（priority、direction 过滤、note） | `classifier.classify` Step 2 | `test_classifier.py::test_tx_type_rules` |
| 同步结构提示（`BillType` 映射、Transfer 低置信度） | `backup_parser.TYPE_MAP`、`sync_service._upsert_sync_row` | `test_sync_parser.py` |
| 默认分支：out→expense；in 无规则→48h AA 候选 `split_in`/无候选 `transfer`（低置信度） | `classifier.classify` Step 3、`_find_aa_candidate` | `test_classifier.py::test_default_branch_aa_candidates` |
| L0 优先级 / 同优先级关键词长度 / `exclude` | `classifier._match_l0` | `test_classifier.py::test_l0_conflicts_and_exclude` |
| L1 收款人映射（具体 channel 优先于通用） | `classifier._match_l1` | `test_classifier.py::test_l1_payee_mapping` |
| L2 六段全天候时间+金额兜底 | `rules.yaml:l2_windows`、`classifier._match_l2` | `test_classifier.py::test_l2_boundaries`、`test_l2_amount_out_of_range_falls_l3` |
| L3 默认 `other` 且低置信度 | `rules.yaml:l3_default`、classifier | `test_classifier.py` |
| 正餐 `sub_tag` 时段推导 | `classifier._meal_sub_tag` | `test_classifier.py` |
| 方向 × tx_type 合法性（表级 CHECK + 应用层） | `001_init.sql` CHECK、`classify_manual_fields`、patch 校验 | `test_classifier.py::test_direction_constraint_table_check`、`test_api_contracts.py` |
| 去重：`(channel, source_bill_id)` 幂等、`external_txn_id`、10 秒疑似重复不丢弃 | `sync_service._upsert_sync_row`、`services.find_possible_duplicate` | `test_sync_parser.py::test_sync_run_idempotent_and_classification`、`test_sync_update_locked_deleted_and_reclassify` |
| CSV 补录 `source_ref` 幂等、回补绑定 `source_bill_id` | `csv_reconcile.batch_import`、`sync_service` 分支 | `test_reconcile.py`（回补分支在 `sync_service` 的 `existing` 分支；批量补录幂等已覆盖） |
| 统计冲抵归因与三色恒等 | `services._attributed_bills`、`monthly_stats` | `test_budget_stats.py::test_three_color_identity_and_attribution`、`test_cross_month_refund_attribution` |
| `small_freq_summary`（≤3000 分 expense） | `services.monthly_stats` | `test_budget_stats.py::test_three_color_identity_and_attribution`、`test_api_contracts.py::test_stats_api` |
| 预算安全线、周期弹性预留、观察模式、继承与次月关闭 | `services.monthly_stats` / `ensure_budget_row` / `put_budget`、`scheduler.close_observation_modes` | `test_budget_stats.py::test_budget_safety_line_pending_and_warning`、`test_budget_inherit_and_observation_close`、`test_no_budget_status` |
| 周期账单（1–31、-1 月末、31 在小月、防双计、错过不补） | `scheduler.run_due_recurring`、`services.compute_next_run` | `test_budget_stats.py::test_recurring_job`、`test_recurring_duplicate_missed_and_month_end` |
| 餐次折叠仅 `meal`+`expense` | `services.group_meals_items`、`routers/bills.list_bills` | `test_api_contracts.py::test_bills_list_grouping_filters_pagination` |
| 周度抽检谓词与三种动作 | `routers/bills.review_only`、`services.patch_bill`、前端 `ReviewView.vue` | `test_api_contracts.py::test_get_patch_unlock_delete_restore`、`test_bills_list_grouping_filters_pagination` |
| `raw_text` 90 天清理 | `scheduler.cleanup_raw_text` | `test_budget_stats.py::test_cleanup_raw_text` |

## 3. 接口清单（PRD §8，31 个端点）

| # | 方法与路径 | 路由模块 | 契约测试 |
| --- | --- | --- | --- |
| 1 | `POST /api/v1/auth/login` | `routers/auth.py` | `test_api_contracts.py::test_health_and_auth_contract` |
| 2 | `POST /api/v1/auth/logout` | `routers/auth.py` | 同上 |
| 3 | `GET /api/v1/auth/me` | `routers/auth.py` | 同上 |
| 4 | `GET /health` | `app/main.py` | 同上（仅 `{"status":"ok"}`） |
| 5 | `GET /api/v1/settings/webdav` | `routers/sync.py` | `test_webdav_settings_contract` |
| 6 | `PUT /api/v1/settings/webdav` | `routers/sync.py` | `test_webdav_settings_contract` |
| 7 | `POST /api/v1/sync/webdav` | `routers/sync.py` | `test_sync_endpoints` |
| 8 | `POST /api/v1/sync/upload` | `routers/sync.py` | `test_sync_endpoints` |
| 9 | `GET /api/v1/sync/status` | `routers/sync.py` | `test_sync_endpoints`、`test_sync_parser.py` |
| 10 | `GET /api/v1/bills` | `routers/bills.py` | `test_bills_list_grouping_filters_pagination` |
| 11 | `GET /api/v1/bills/{id}` | `routers/bills.py` | `test_get_patch_unlock_delete_restore` |
| 12 | `POST /api/v1/bills` | `routers/bills.py` | `test_manual_bill_create_and_validation` |
| 13 | `PATCH /api/v1/bills/{id}` | `routers/bills.py` | `test_get_patch_unlock_delete_restore` |
| 14 | `DELETE /api/v1/bills/{id}` | `routers/bills.py` | 同上 |
| 15 | `POST /api/v1/bills/{id}/restore` | `routers/bills.py` | 同上 |
| 16 | `POST /api/v1/bills/batch_import` | `routers/bills.py` → `csv_reconcile.batch_import` | `test_reconcile.py::test_batch_import_idempotency_and_errors`、`test_reconcile_and_import_via_api` |
| 17 | `POST /api/v1/reclassify` | `routers/bills.py` → `services.reclassify_month` | `test_api_contracts.py::test_reclassify_api` |
| 18 | `POST /api/v1/reconcile/csv` | `routers/reconcile.py` → `csv_reconcile.reconcile_csv` | `test_reconcile.py` |
| 19 | `GET /api/v1/stats/monthly` | `routers/stats.py` → `services.monthly_stats` | `test_api_contracts.py::test_stats_api`、`test_budget_stats.py` |
| 20 | `GET /api/v1/stats/rules` | `routers/stats.py` → `services.stats_rules` | `test_api_contracts.py::test_stats_api`、`test_budget_stats.py::test_stats_rules_counts` |
| 21 | `GET /api/v1/budgets/{month}` | `routers/budgets.py` | `test_api_contracts.py::test_budgets_api` |
| 22 | `PUT /api/v1/budgets/{month}` | `routers/budgets.py` | 同上 |
| 23 | `GET /api/v1/recurring` | `routers/recurring.py` | `test_api_contracts.py::test_recurring_api` |
| 24 | `POST /api/v1/recurring` | `routers/recurring.py` | 同上 |
| 25 | `PATCH /api/v1/recurring/{id}` | `routers/recurring.py` | 同上 |
| 26 | `DELETE /api/v1/recurring/{id}` | `routers/recurring.py` | 同上 |
| 27 | `GET /api/v1/categories` | `routers/categories.py` | `test_api_contracts.py::test_categories_api` |
| 28 | `POST /api/v1/categories` | `routers/categories.py` | 同上 |
| 29 | `PATCH /api/v1/categories/{code}` | `routers/categories.py` | 同上 |
| 30 | `DELETE /api/v1/categories/{code}` | `routers/categories.py` | 同上 |
| 31 | `GET /api/v1/export` | `routers/export.py` | `test_api_contracts.py::test_export_api` |

通用约定（PRD §8.0 / §10.2）：

| 约定 | 实现 | 测试 |
| --- | --- | --- |
| 统一错误体 `{code, message}` 与 400/401/403/404/409/500 | `app/errors.py`、`app/main.py` handlers | `test_api_contracts.py` 各用例 |
| 未登录 401、Cookie `HttpOnly; Secure; SameSite=Strict`、API Key 常量时间比较 | `app/auth.py` | `test_health_and_auth_contract` |
| 请求 ID 与结构化 JSON 访问日志（不含敏感原文） | `app/main.py` 中间件 | 日志输出 + 代码审查；`test_health_and_auth_contract` 等不打印敏感字段 |
| 同源静态托管 + SPA fallback | `app/main.py:spa_fallback` | 构建后手工验收（`frontend/dist`） |
| 限流与 Nginx 约定 | `deploy/nginx.conf` | 部署清单（手工） |

## 4. 前端与部署（PRD §9 / §10 / §11）

| 需求 | 实现 | 验收 |
| --- | --- | --- |
| 9 个页面/模块、全局四态、月份切换、浅色主题 | `frontend/src/views/*`、`App.vue`、`styles.css` | `npm run build` 成功；手工走查 |
| 首页 4 卡、三色构成条与展示规则（非当前月/无预算/观察模式/净额≤0） | `views/HomeView.vue` | 与 PRD §9.3 对照 |
| 流水餐次折叠、微调/解锁/删除恢复、筛选分页 | `views/BillsView.vue`、`components/BillLine.vue` | 手工走查 |
| 记一笔/历史补录（biz_date 预览、类型方向联动） | `views/NewBillView.vue` | 手工走查 |
| 周度抽检三动作（确认/修改并确认/标记重复并删除） | `views/ReviewView.vue` | 手工走查 |
| 分类管理、CSV 对账、设置（预算/周期/WebDAV/同步/导出） | `views/CategoriesView.vue`、`ReconcileView.vue`、`SettingsView.vue` | 手工走查 |
| manifest + 最小 Service Worker（API network-only）+ 安装/离线提示 | `frontend/public/manifest.webmanifest`、`sw.js`、`main.js` | 构建产物含 manifest/sw/icons；HTTPS 下可安装 |
| 部署物：systemd（单 worker、TZ、权限）、Nginx（限流、上传不限大小、HTTPS/HSTS） | `deploy/*` | 按 `deploy/README.md` 执行 |
| 验收指标（P95<300ms、对账<0.5%、抽检改错<10%、告警≤1h） | 压测/试点记录 | **待 M5 在真实服务器与试点月验收** |

## 5. M5 进展与剩余门禁

已完成（2026-12-27）：

- 已部署到实际服务器 `/opt/account-book`：`systemctl is-active ledger` = active，`uvicorn --workers 1` 单 worker，调度器已启动（Asia/Shanghai 04:00/04:05/04:10 + 每小时告警）。
- Nginx 站点 `app.gyx-a.cn` 已启用（复用通配证书 `/etc/nginx/cert/wildcard.gyx-a.cn.*`，限流/上传不限大小/SPA fallback/manifest MIME 已配置）；外部验证 `/health`、`/`、PWA 资源、未登录 401、登录后 `/stats/monthly` 通过。
- 生产 `.env` 已生成随机 `API_KEY`、`SESSION_SECRET` 与 PWA 访问口令哈希（文件权限 600，不入 git）。

仍待用户侧材料/时间：

1. 真机 `.pk` 备份包复核解析（当前仅同构夹具验证）。
2. 在 PWA 设置页填入实际 WebDAV 地址/账号并保存；在服务器 `.env` 填入 `SMTP_*` 后重启服务并做邮件告警演练（当前 `email_configured=false`，仅日志 + PWA 横幅）。
3. 按 `deploy/README.md` 完成手机端 OCR 模式与「全自动记账」配置，产生真实账单并首轮同步。
4. 试点 ≥ 1 个完整自然月（至少 1 次月末 CSV 对账、4 次周度抽检）并记录 §10.6 指标。
