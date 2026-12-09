# 数据模型与持久化（当前工作树）

实际 `init_db()` / `get_db_connection()`：`services/db.py`；提交/去重：`services/submission_service.py`。未搬迁既有媒体，路径由平台 service 决定。

- DB：`<DATA_DIR>/twitter_saver.db`（Docker 映射为宿主 `./docker-data/twitter_saver.db`）。`tasks` 一行兼作任务与归档记录：`id`、`url`、`canonical_key`、`content_type`、`status`、`created_at`、`processed_at`、`save_path`、`error_message`、`tweet_id`、作者、`tweet_text`、`media_count`、retry 字段、`share_slug` 等。`status` 使用 `pending/processing/completed/failed`；`processed_at` 不可一概当完成时间。`media_count` 因平台口径不同，不是可靠的附件数。
- 新增 `tasks.canonical_key TEXT` 与普通索引 `idx_canonical_key`，无唯一约束。提交使用 SQLite `BEGIN IMMEDIATE`，在同一事务内按 canonical key 查重并插入。X status/article 按 ID、YouTube 按 video ID、Reddit/Pinterest/Threads/XHS 按可识别 ID，其它网址按标准化 URL 建 key。已有 DB 的空 key 在 `init_db()` 时回填；处理旧同内容多行时保留旧行，不删除媒体。跨域短链或来源 ID 不可提取时不能保证完全去重。
- 新增 `task_tags(task_id, tag)`，联合主键，外键到 `tasks.id`；连接启用 `PRAGMA foreign_keys=ON`，删除任务时关联标签级联删除。只有 Telegram `#tag` 提交/重复提交赋值；UI 标签管理尚未实现。标签不等于源内容中的 hashtag。
- `app_settings`、`api_keys`、`tasks_fts` 仍沿用上游。FTS5 trigram 存标题、作者和文本，完成后由 handler 写入；媒体 **不**入 SQLite。`api_keys` 为空时原 `/api/submit` 校验放行，部署需要额外限制访问。头像/缩略图/视频有无取决于实际下载。
- `PRAGMA user_version=1` 标识此次新增结构。对已有、未标记版本的 DB，迁移前用 SQLite backup API 生成 `twitter_saver.db.before-submission-v1.bak`；新库无备份。该备份与 DB 均在 `DATA_DIR`，必须跟随媒体一起备份。重复执行 `init_db()` 不删任务/文件。已用含旧任务与 `save_path` 的测试验证原位迁移和备份，尚未在真实历史大库上演练。

```text
./config.ini                         # Bot token 与应用配置；Git 忽略，Docker 单独挂载
./docker-data/                       # 宿主持久目录；Git / Docker build 忽略
  twitter_saver.db
  twitter_saver.db.before-submission-v1.bak  # 仅迁移旧库时
  users.json, secret_key.txt, telegram_owner.json
  xhs/cookies.json
  saved_tweets/YYYY/MM/<item>/        # 各平台现有布局，绝非统一 schema
    metadata.json
    content.txt / content.md / content.html   # 条件存在
    images/* / videos/* / thumbnails/* / avatar.* / subtitles/*
```

YouTube 本机任务实际写出 `videos/video.mp4`、`thumbnails/cover.jpg`、字幕及 transcript；普通网页写出 HTML/Markdown/text/metadata。这两项目录与 FTS 已核对。X/Reddit 测试没有成功的本地目录，不能据此推断媒体落盘。远端删帖不会触发本地删除；用户手动删除行为仍沿用上游 `/delete/<id>`，尚未做全面删除安全回归。
