# 部署手册（Auto Ledger）

目标环境：Ubuntu（2C2G 足够）、Python 3.11+、Nginx、SQLite 3、单 worker uvicorn。

> 服务器域名、SSH 别名、WebDAV 账号、SMTP 授权码等敏感信息只保存在本机（不入 git）。仓库内配置统一使用 `ledger.example.com` 占位。

## 1. 目录约定（服务器）

```
/opt/account-book/
├── backend/                 # 本仓库 backend/
├── frontend/dist/           # 本仓库 frontend/ 构建产物
├── .venv/                   # Python 虚拟环境
├── .env                     # 环境变量（权限 600，勿入 git）
└── backend/data/ledger.db   # SQLite（权限 600，WAL 文件同目录）
```

## 2. 首次安装

```bash
sudo useradd --system --create-home --shell /usr/sbin/nologin ledger
sudo mkdir -p /opt/account-book && sudo chown -R ledger:ledger /opt/account-book
cd /opt/account-book
# 上传/克隆仓库内容到 backend 与 frontend（前端在本地或服务器 npm ci && npm run build）
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cp deploy/.env.example .env && chmod 600 .env
# 编辑 .env：API_KEY / SESSION_SECRET / APP_ACCESS_PASSWORD_HASH / DATA_DIR / SMTP*
```

生成口令哈希：

```bash
.venv/bin/python -c "from argon2 import PasswordHasher; print(PasswordHasher().hash('你的访问口令'))"
```

生成随机密钥：

```bash
openssl rand -hex 32
```

## 3. systemd 与 Nginx

```bash
sudo cp deploy/ledger.service /etc/systemd/system/ledger.service
sudo systemctl daemon-reload
sudo systemctl enable --now ledger
sudo journalctl -u ledger -f          # 查看结构化 JSON 日志
curl -s http://127.0.0.1:8000/health  # {"status":"ok"}

sudo cp deploy/nginx.conf /etc/nginx/sites-available/ledger.conf
# 修改 server_name / ssl_certificate 路径，然后用 certbot 或 acme.sh 签发并自动续期证书
sudo ln -s /etc/nginx/sites-available/ledger.conf /etc/nginx/sites-enabled/ledger.conf
sudo nginx -t && sudo systemctl reload nginx
```

## 4. 手机端配置（方案 A）

按 PRD §3.2 / §3.3 执行，关键项：

1. 安装 `AutoAccounting 4.0.1`（`auto.index.version = 202`，包名 `net.ankio.auto`），工作模式选 OCR（Shizuku 优先，否则无障碍）。
2. 权限：通知使用权、无障碍、短信、通知权限、悬浮窗（`SYSTEM_ALERT_WINDOW`）、后台弹出界面、自启动、省电无限制、多任务锁定。
3. 记账设置：**开启「全自动记账」**（`autoRecordBill = true`），不要保留出厂默认（默认会逐笔弹编辑对话框且取消等于删单）。「自动记录账单时显示提醒」可关以彻底静默。
4. 记账应用设为「仅自动记账」；`bookName = 默认账本`（与后端 `source_book_name` 一致）。
5. WebDAV：填地址/用户名/密码并开启自动备份；上传目录 `<webdav_url>/AutoAccounting`，保留数量 ≥ 3。
6. **同步节奏（方案 A）**：想看账 / 周度抽检 / 月末复盘前，打开一次 AutoAccounting 再退出到后台触发备份，然后在 PWA 设置页点「立即同步」；或等次日 04:10 定时拉取。不要求每天打开。

## 5. 验证清单

```bash
curl -s https://<domain>/health                       # {"status":"ok"}
curl -s -o /dev/null -w '%{http_code}\n' https://<domain>/api/v1/bills   # 401（未登录）
# 在 PWA 登录后于设置页配置 WebDAV，再用真机备份包验证上传/同步
curl -X POST https://<domain>/api/v1/sync/upload \
  -H "X-API-Key: $API_KEY" -F "file=@backup_4.0.1(202)_<毫秒时间戳>.pk"
```

- 告警演练：错误 WebDAV 密码 → 连续 2 次失败/超过 40h 未成功 → 邮件；备份包过期由 `backup_stale_threshold_hours`（默认 168h）控制。
- 若 SMTP 未配置：仅日志 + PWA 顶部红色横幅。
- 备份：仅需保留 `backend/data/ledger.db`（停服复制最稳妥）；导出接口 `GET /api/v1/export?format=csv|json` 由用户自行保管。

## 6. 常见问题

- **数据库锁**：确认只运行单 worker（`--workers 1`）；SQLite 已启用 WAL + `busy_timeout=5000`。
- **收不到邮件**：检查 `.env` 中 `SMTP_HOST/PORT/USER/PASSWORD/ALERT_EMAIL_TO` 是否齐全，`GET /api/v1/settings/webdav` 的 `email_configured` 应为 true。
- **同步总是 skipped 很多**：属于幂等正常行为；`inserted=0` 说明无新账单。
- **页面刷新 404**：检查 Nginx `try_files $uri $uri/ /index.html` 与 `root` 是否指向 `frontend/dist`。
- **时区**：systemd 与 `.env` 均已设置 `TZ=Asia/Shanghai`；客户端日期仅展示，业务日一律由服务端计算。
