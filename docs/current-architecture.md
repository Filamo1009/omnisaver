# OmniSaver 当前架构（Milestones 1–3 工作树）

源码：`app.py`、`services/submission_service.py`、`services/telegram_bot.py`、`services/background.py`、`services/db.py`；本文件不代表 Docker/Telegram 已实机验收。

```text
Web /submit ───────┐
REST /api/submit ──┼─> submission_service.detect_submission/submit_url
Telegram 长轮询 ──┘       │ URL 归一化、canonical_key 去重、task_tags、tasks(pending)
                         └─> background.enqueue_task → 平台 service → SAVE_PATH 文件 + DB/FTS
```

- Web 表单保留登录要求；REST 保留原有 session/API-key 校验（**若未配置 API key，原实现会放行**）；Telegram 保留首个 `/start` owner、非 owner 拒绝，现可逐条处理消息内多个 URL 并解析 `#tag`。三个入口共用分类和入队，返回 `queued` 而非虚称已下载。
- `background.py` 仍按 `tasks.content_type` 调用现有平台 handler，未改 scraper。单进程 queue + DB 的 pending 恢复逻辑沿用上游；X 可自动重试，其它平台通常直接失败。保存目录由各平台 handler 建立；完成后写 `tasks` 路径和 FTS。分类有专用处理器的站点见 [platform-support.md](platform-support.md)。
- `run_web.py` 是 Docker CMD：初始化 DB、服务、pending queue、后台线程、可选 Telegram polling、可选 XHS 自动保存，最后监听容器端口 6201。本机临时验证使用 Python venv 监听 `127.0.0.1:6201`，**不是开机自启**。
- `docker-compose.yml` 改为构建本 fork，主服务宿主端口只绑 `127.0.0.1:6201`；`docker-data/`、`config.ini` 与 XHS cookie 挂载持久化，sidecar 端口不向宿主开放。镜像构建/容器启动尚未验证；已有 Tailscale Serve 的 `/` 属于其他服务，不要覆盖。
- 当前保存页仍是上游 `templates/saved.html`；`/api/saved` 读已完成的任务、支持现有分页/文本筛选，`/media/<id>/...` 读本地媒体。Media Wall、新 Archive API、收藏/未读/标签管理属于后续里程碑，**本轮未实现**。
- 鉴权边界要注意：上游 `login_required` 跳过 `/api/`，部分读取/维护 API 未单独鉴权，故当前仅允许 loopback/tailnet 访问；不能把 tailnet 代理误设为公开入口。`/api/submit` 的无-key 放行也是现存行为，接入多人 tailnet 前需审视。

## 本机核对

- 相关测试：53 passed。上游全套原始基线：74 passed、53 failed（旧测试与当前实现脱节），未声称全绿。
- 四个真实任务：YouTube、普通网页 `completed` 且本地文件/FTS 已核对；X 安装缺失的 Playwright Chromium 后仍出现“所有提取策略都失败了”，正在自动重试；Reddit 公共 JSON 被挡且无 rdt-cli/OAuth，`failed`。
- Docker 公共镜像拉取原本卡在本机 Docker credential helper；使用临时无凭据配置后 `busybox` 可拉取。构建仍需完成验收。Telegram 仅模拟测试，未配置真实 Bot token/owner 对话。
