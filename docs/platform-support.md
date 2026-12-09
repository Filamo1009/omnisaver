# 平台支持基线（源码能力 ≠ 抓取成功）

分类与保存分派分别见 `services/submission_service.py`、`services/background.py`。下列“可尝试”只表示已有 service/handler；媒体、头像、缩略图均取决于来源及下载是否成功，不保证每条都有。文件主要写到 `SAVE_PATH/YYYY/MM/<item>/`，详情见 [data-model.md](data-model.md)。

| 平台 / `content_type` | 文本/元数据 | 本地媒体与缩略图（条件） | 认证/抓取依赖（源码） | 实测 |
|---|---|---|---|---|
| X/Twitter / `tweet` | `FileManager` 内容、metadata | `MediaDownloader` 图片/视频/头像，视频使用 yt-dlp | xreach 或 Playwright；部分内容需 cookie | 本机 NASA 测试失败：浏览器装好后仍提取失败 |
| YouTube / `youtube` | metadata、文本、字幕 | 视频与封面；频道头像需 API key | yt-dlp | **成功**：视频、封面、字幕、FTS 已核对 |
| 小红书 / `xhs` | 文本、metadata | 图片/视频/封面/头像 | 短链解析、cookie、mcporter sidecar、Playwright/yt-dlp | 未验收 |
| 微信公众号 / `wechat` | 文章文本、metadata | 图片及可获取的视频 | 微信抓取工具；可能需 cookie | 未验收 |
| 抖音/TikTok / `douyin` | 文本、metadata | 视频、封面 | Playwright；部分 yt-dlp 路径 | 未验收 |
| 微博 / `weibo` | 文本、metadata | 图片/视频/缩略图/头像 | Playwright | 未验收 |
| Bilibili / `bilibili` | 文本、metadata | 视频、封面/头像 | Playwright、yt-dlp、可选 cookie | 未验收 |
| 快手 / `kuaishou` | 文本、metadata | 视频、封面/头像 | Playwright | 未验收 |
| Instagram / `instagram` | 文本、metadata | 图片/视频/封面/头像 | Playwright、yt-dlp；登录需求随页面变化 | 未验收 |
| 知乎 / `zhihu` | 文本、metadata | 图片/头像 | Playwright、可选 cookie/profile | 未验收；普通 question URL 不属于专用 handler |
| Pinterest / `pinterest` | 文本、metadata | 图片/视频/封面/头像 | Playwright；短链解析 | 未验收 |
| Reddit / `reddit` | 文本、metadata | 图片/视频/封面/头像 | rdt-cli → 公共 JSON → OAuth fallback；cookie 可选 | **失败**：公共 JSON 被挡，本机无 rdt-cli/OAuth |
| Threads / `threads` | 文本、metadata | 图片/视频/封面/头像 | Playwright | 未验收 |
| 飞书/Lark / `feishu` | 公开文档正文、metadata | 嵌入图片 | Playwright；私密文档 cookie 仍 TODO | 未验收 |
| 普通网页 / `webpage` | 阅读模式 HTML、文本、metadata | 文内图片（视页面） | Playwright + Readability，静态 trafilatura 回退 | **成功**：Example Domain 文本与 FTS 已核对 |

不将 Facebook 算作专用平台：现有 UI 有筛选，但没有对应后台处理器，链接只能走网页兜底。平台各自 `metadata.json` 没有统一字段；视频未下载/媒体失败时不要把“任务已入队”视为可离线浏览。本文状态来自本机独立测试，不代表 Telegram Bot、Docker、重启或所有站点已验收。
