# 夸克网盘 AI 自动推广系统 · 设计文档

- 日期：2026-12-09
- 状态：已与需求方确认，进入实施
- 运行环境：Windows + Python 3.13（本机）

## 1. 意图与目标

用户运营夸克网盘分享（分享链接被访问即可产生收益）。需要一个**启动即托管**的本地系统：

1. 每天在固定时段自动采集安全、公开、无版权风险的热点素材。
2. 用 AI 把素材与用户自己的夸克分享链接匹配，生成多平台差异化文案和防屏蔽资源卡片图。
3. 定时自动投放到已配置的渠道，并记录每一次生成的标题、正文、配图、链接、平台、时间与结果。
4. 提供浏览器可访问的 Web 数据面板，按**日 / 月 / 年**汇总与下钻查看 AI 发布数据、内容明细、失败原因。

一句话验收：双击 `start.bat` 后，`http://127.0.0.1:8899` 能打开面板；点「立即执行」能跑完整条流水线；数据库里有草稿、发布记录、运行日志；切换日/月/年统计数字随之变化。

## 2. 非目标（v1 不做）

- 多用户、登录、权限体系（本机单人使用，绑定 127.0.0.1）。
- 通过非公开接口自动在夸克网盘创建分享（接口易变、有风控）。分享链接由用户在「资源库」录入，支持批量导入。
- 抓取小红书 / 抖音 / 淘宝 / 付费短剧 / 商业网课 / 盗版电子书等**高反爬或高版权风险**来源。
- 突破平台风控的全自动发帖。需要登录态的平台走「浏览器预填 + 人工点发送」或「导出打包」，见 §7。

## 3. 约束

- 零外部服务依赖即可跑通：没有大模型 Key 时自动降级为模板写作，流水线仍然完整落库。
- 前端不依赖 CDN（内网 / 断网可用），图表用手写 SVG。
- 单进程、单写入者：SQLite 是唯一真相来源，只允许 `repo.py` 读写。
- 所有外部抓取只取「标题 + 短摘要（≤200 字）+ 原文链接」，正文转载不做，规避版权风险。
- 所有渠道/发布器均可在面板独立开关，单个渠道失败不中断整轮运行。

## 4. 方案取舍

| 方案 | 做法 | 优点 | 缺点 | 结论 |
| --- | --- | --- | --- | --- |
| A 全自动发帖矩阵 | Playwright 直连贴吧/小红书，批量自动发 | 量大 | 强风控、易封号、平台条款风险 | 不采用为默认 |
| B 纯 API 官方渠道 | 只发公众号草稿 / Webhook / 自建站 | 稳定、合规 | 渠道少，贴吧类拿不到 | 采用为**默认** |
| C 安全采集 + AI 工厂 + 多投放端 + 面板 | 采集公开源 → 匹配 → 生成 → 多渠道投放（官方 API 全自动，登录态渠道半自动） | 安全、可持续、可观测 | 登录态渠道需要人工一步 | **采纳** |

已选 C。核心理由：用户要的是「长期稳定收益」，不是一次性冲量；封号会直接归零。

## 5. 系统结构

单进程 FastAPI，启动时同时挂载 Web 面板和后台调度器。

```
main.py                      # 组装 FastAPI、静态目录、生命周期、启动/停止调度器
quark_promo/
  config.py                  # Settings 读写 config.json，默认值，密钥掩码
  models.py                  # 领域类型（Resource / Candidate / Draft / Publish / Run / Event）
  db.py                      # SQLite 连接（WAL）、建表 DDL、轻量迁移
  repo.py                    # 唯一 SQL 出入口：CRUD + 日/月/年聚合
  compliance.py              # 域名黑名单、摘要截断、链接安全检查
  sources/
    base.py                  # Source 协议 + RawItem
    github.py                # GitHub Search API（公开，无 Key）
    hackernews.py            # HN Algolia API（公开）
    rss.py                   # 白名单 RSS/Atom（标准库解析）
    registry.py              # 名称 -> Source 实例
  pipeline/
    matcher.py               # 候选 ↔ 资源关键词打分
    llm.py                   # OpenAI 兼容客户端（默认 DeepSeek），超时/重试/降级
    writer.py                # 各平台提示词、输出清洗、模板降级
    card.py                  # Pillow 生成 1080×1440 资源卡片图
    runner.py                # 一轮运行编排：采集→匹配→生成→投放→落库
  publishers/
    base.py                  # Publisher 协议 + PublishResult
    local_site.py            # 生成 public/ 资源搜索站（全自动、零风险）
    webhook.py               # 企微/飞书/Telegram/自定义 JSON 推送
    wechat_mp.py             # 公众号 draft/add 官方接口
    export.py                # 按平台导出「文案+配图」打包，供半自动发布
    registry.py              # 名称 -> Publisher 实例
  api/
    routes_stats.py          # 概览、趋势、平台分布
    routes_content.py        # 草稿/发布明细、重投
    routes_resources.py      # 资源库 CRUD + 批量导入
    routes_ops.py            # 运行日志、立即执行、设置读写、健康检查
  web/
    index.html, style.css, js/{api,charts,views,app}.js
data/
  promo.db                   # SQLite
  cards/                     # 生成的卡片图
public/                      # 资源搜索站输出（/public 静态挂载）
output/                      # 按平台导出目录
config.json
```

状态归属（**Foundational Thinking / 单一所有者**）：

| 状态 | 唯一所有者 | 说明 |
| --- | --- | --- |
| 全部业务数据 | `repo.py` + SQLite | 其他模块只传模型，不写 SQL |
| 一次运行的生命周期 | `runner.py` | 运行状态行 + 事件流 |
| 调度计划 | `scheduler.py` | 设置变更后整体重建 job |
| 公众号 access_token | `wechat_mp.py` 实例内缓存 | 带过期时间 |
| 卡片图文件 | `card.py` 生成，`draft.image_path` 记录 | 文件名为 draft_id |

## 6. 数据模型

```sql
resources(id, title, keywords, share_url, share_code, category, note,
          active, created_at, updated_at)
candidates(id, run_id, source, title, url, summary, tags, score, resource_id, created_at,
           UNIQUE(source, url))
drafts(id, run_id, candidate_id, resource_id, platform, title, body, hashtags,
       image_path, provider, model, status, error, created_at)
publishes(id, draft_id, platform, channel, target, url, status, error, latency_ms, created_at)
runs(id, trigger, started_at, finished_at, status, candidates, matched, drafts,
     published, failed, note)
events(id, run_id, level, stage, message, created_at)
```

枚举：

- `drafts.status`: `generated` | `failed`
- `publishes.status`: `success` | `failed` | `manual`（导出/预填等待人工发送）
- `runs.status`: `running` | `success` | `partial` | `failed`

统计口径（面板必须与此一致）：

- 生成内容数 = `drafts.status='generated'` 的行数。
- 发布成功数 = `publishes.status='success'` 的行数；成功率 = success / (success + failed)。
- 推广链接数 = 时间窗内被投放过的 `distinct resource_id`。
- 平台分布 = 按 `publishes.platform` 分组计数（含 `manual`，单独着色）。
- 日视图按小时分桶，月视图按天分桶，年视图按月分桶；时间统一 `Asia/Shanghai`。

## 7. 投放渠道

| 渠道 | 平台标记 | 自动化程度 | 前置条件 | 风险 |
| --- | --- | --- | --- | --- |
| 自建资源搜索站 `local_site` | `site` | 全自动 | 无 | 无 |
| 导出打包 `export` | 各内容平台 | 全自动生成文件 | 无 | 无 |
| Webhook `webhook` | `webhook` | 全自动 | 填 URL | 低 |
| 公众号 `wechat_mp` | `wechat_mp` | 全自动建草稿 | appid/secret + IP 白名单 | 低 |
| 浏览器预填（v1.1） | 知乎/贴吧/B站 | 半自动（打开编辑器并填好内容，人工点发布） | 本机登录态 | 中 |

默认开启 `local_site` + `export`，其余默认关闭，用户在面板里开。

### 7.1 资源来源：夸克网盘目录（v1.2）

面板新增「夸克网盘」页签，通过夸克官方分发的 CLI 完成 OAuth 授权，不保存密码、不逆向私有接口。授权后可浏览目录、勾选文件夹批量生成分享链接（默认私密链接 + 永久有效），链接与提取码直接写入资源库。

- CLI 安装：`scripts/install_quark_cli.py` 复刻官方 `install.sh` 的下载步骤，Windows 没有 bash 也能装。
- 授权状态由 CLI 保存在用户目录 `~/.quarkclouddrive`，不进入本项目仓库。
- 单个文件夹分享失败只记入 `failed` 列表，不影响其他条目。
- 生成的关键词从文件夹名粗提，入库后可在资源库继续编辑。

## 8. 采集源（全部公开、免登录）

| 源 | 接口 | 频率控制 | 版权处理 |
| --- | --- | --- | --- |
| `github` | `GET api.github.com/search/repositories` | 每轮 ≤3 个查询，未认证 10 次/分 | 仅标题 + 描述前 200 字 + 仓库链接 |
| `hackernews` | `GET hn.algolia.com/api/v1/search` | 每轮 ≤3 查询 | 仅标题 + 链接 |
| `rss` | 白名单 Feed，标准库解析 | 每轮 ≤5 个 Feed | 仅标题 + 摘要前 200 字 + 原文链接 |

`compliance.py` 内置域名黑名单（影视站、盗版书站、破解站、付费课站、强反爬站），命中即丢弃并记 `events`。黑名单可在 `config.json` 扩展。

## 9. AI 生成

- 客户端：OpenAI 兼容 `POST {base_url}/chat/completions`，`Authorization: Bearer`。默认 `base_url=https://api.deepseek.com`、`model=deepseek-flash`、`temperature=0.8`、`extra_body={"thinking":{"type":"disabled"}}`（非 DeepSeek 提供方需清空）。
- 平台提示词：公众号（盘点体 800–1200 字）、知乎（干货第一人称 600–900 字）、贴吧（互助短帖 150–250 字）、小红书（300 字 + emoji + 话题）。
- 反 AI 味约束：禁用「首先/其次/总之/综上/总而言之」，禁用长破折号，要求出现具体数字、具体文件名、具体使用场景。
- 降级：无 Key、超时、非 200、空响应 → 模板写作，`provider='template'`，运行不失败，面板可见。
- 每轮上限：候选 6 条、草稿 9 条（可配），防止刷量。

## 10. API

```
GET  /api/health
GET  /api/stats/overview?range=day|month|year&anchor=YYYY-MM-DD
GET  /api/stats/trend?range=&anchor=
GET  /api/stats/platforms?range=&anchor=
GET  /api/drafts?range=&anchor=&platform=&status=&q=&page=&size=
GET  /api/drafts/{id}          # 含正文、卡片图、关联 publishes
GET  /api/runs?limit=20
GET  /api/runs/{id}            # 含 events
POST /api/run-now              # 后台触发，返回 run_id
POST /api/drafts/{id}/republish
GET/POST/PUT/DELETE /api/resources[/{id}]
POST /api/resources/import     # {text} 支持 CSV 或 JSON 数组
GET  /api/settings
PUT  /api/settings             # 保存并重建调度
GET  /api/channels             # 渠道清单 + 是否启用 + 前置条件
```

## 11. 面板

单页四区，无 CDN：

1. 顶栏：日期选择、日/月/年切换、调度状态（运行中/下次执行时间）、立即执行、设置。
2. 指标卡：生成内容数、发布成功数、成功率、活跃资源数、主力平台。
3. 图表：趋势折线（SVG）+ 平台分布环形图（SVG）+ 每平台成功/失败条。
4. 明细：内容表（时间/平台/标题/链接/状态/操作），点开抽屉看正文、卡片图、发布回执；运行日志表；资源库表；设置表单。

## 12. 失败与幂等

- 单个采集源失败：记录 event，继续其他源。
- 单个平台生成失败：draft.status=failed，继续。
- 单个渠道投放失败：publish.status=failed + error，继续。
- `POST /api/run-now` 在有 `running` 运行未结束时直接返回该 run_id，不并发跑第二轮。
- 同一 `(source,url)` 候选用 `UNIQUE` 去重，重复采集不会重复生成。
- 调度用 `coalesce=True, max_instances=1, misfire_grace_time=3600`，休眠后唤醒只补跑一次。

## 13. 安全

- 仅监听 127.0.0.1。
- API Key 在 `GET /api/settings` 中返回掩码；日志不打印 Key。
- 资源链接仅接受 `http/https`；卡片文件名由 draft_id 生成，不接受用户输入路径。
- 不提供删除历史记录的批量危险操作，仅单条删除资源。

## 14. 验证清单

1. `python -m compileall quark_promo main.py` 通过。
2. 后台启动服务，`GET /api/health` 返回 ok，`get_jobs()` 有 3 个时间点。
3. `POST /api/resources` 建资源 → `POST /api/run-now` → 轮询 `GET /api/runs/{id}` 到 `success`。
4. 断言 `GET /api/drafts` 有数据、`image_path` 文件存在、`GET /api/stats/overview` 计数与库内一致。
5. 浏览器打开 `/` 截图，确认指标、图表、明细渲染。
6. 重启进程，数据仍在；`next_run_time` 重新计算。
7. 断网或清空 Key 再跑一轮，走模板降级且不报错。

## 15. 遗留与后续

- v1.1：浏览器预填发布器（知乎/贴吧/B站），Playwright + 本机登录态，人工确认发送。
- v1.2：夸克网盘文件夹「一键生成分享」辅助（打开网页并复制，不做接口逆向）。
- v1.3：按资源点击转化估算（面板接入手工回填的收益，做 ROI 表）。

## 16. 实施状态（2026-12-09）

已实现：§5 全部模块、§6 数据表、§10 全部接口、§11 五个页签、§12 幂等与失败隔离、§7 前四个渠道。

实施中的两处修正，已反映到代码与测试：

- 匹配最初只做字面命中，中文关键词对英文素材完全失效（实测最高分 0.12、整轮零产出）。加入同义词组、连字符与复数归一化、多词短语保护，并把同义词归组避免重复关键词稀释分数；阈值从 0.34 降到 0.30。实测同一条素材由 0.12 提升到 0.41。
- 匹配为零时原先直接结束，资源站不更新。改为仍然重建资源站并记一条运行，面板显示「素材与资源无匹配」。
- 每轮都记一次资源站投放会让「发布成功」虚增。改为按资源集合与站点标题算指纹，未变化时跳过重建与计数。

未实现：§7 的浏览器预填渠道（v1.1）；夸克分享链接自动创建已由 §7.1 的官方 CLI 方案覆盖。

验证：20 项单元测试、32 项端到端冒烟测试全部通过，冒烟覆盖真实网络采集、卡片图、统计口径、设置回写、CSV 导入。

