# A 股 AI Agent 概念板块每日热度榜

每天北京时间 11:00 自动抓取东方财富「AI智能体」概念板块（BK0809）全部成分股，按
**成交额 40% + 涨跌幅 30% + 资金净流入 20% + 新闻提及 10%** 计算热度综合分，取 Top 10，
为每只股票生成严格少于 50 字的摘要与当日关键新闻链接，并并发推送到企业微信、飞书、钉钉、
Telegram、邮件。

## 业务映射

| 业务要求 | 实现 |
| --- | --- |
| 每天 11:00（北京时间）自动运行 | 内置常驻调度 `schedule`，固定 UTC+8，默认 `11:00`（`RUN_AT` 可调） |
| 抓取 AI Agent / 智能体概念板块成分股 | 东方财富数据中心 `RPT_BOARD_CONSTITUENT`，默认板块 `BK0809 / AI智能体`；代码留空可按名称别名查找 |
| 热度综合分排序取 Top 10 | 板块内 min-max 归一化后按 40/30/20/10 加权，同分按成交额、涨跌幅、代码稳定排序 |
| 每只股票 `<50` 字摘要 + 当日新闻链接 | 基于涨跌幅、成交额、主力资金、当日新闻数生成确定性摘要（最长 49 字）；附带 1~N 条当日新闻链接，默认 2 条 |
| 同步推送到任意聊天平台 | 企业微信、飞书、钉钉、Telegram、SMTP 邮件；单次运行并发推送、渠道间互不阻塞 |

## 数据流

```text
                    ┌─ 东方财富数据中心：板块 BK0809 成分股（202 只，分页）
                    ├─ 腾讯行情：名称 / 现价 / 涨跌幅 / 成交额（50 只一批）
定时 11:00 ──► 抓取 ─┼─ 新浪资金流：超大单 + 大单净额 = 主力净流入（50 只一批，顺序请求）
                    └─ 东方财富搜索：每只股票当日新闻（并发 8，失败单票降级 0 条）
                              │
                              ▼
                    归一化 → 加权热度分 → Top 10 → <50 字摘要 + 关键新闻链接
                              │
                              ├─► examples / data/reports/YYYY-MM-DD-BK0809.json
                              └─► 并发推送：企业微信 / 飞书 / 钉钉 / Telegram / 邮件
```

## 快速开始

要求 Python 3.10+（已在 Python 3.12 / Windows 验证）。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

Copy-Item .env.example .env
# 编辑 .env，至少配置一个推送渠道；只想看报告可跳过

# 1) 只生成报告并打印 Markdown，不推送（不需要渠道凭证）
python -m aiagent_hotspot run --dry-run

# 2) 立即执行一次并推送
python -m aiagent_hotspot run

# 3) 常驻运行：每天 11:00（北京时间）自动执行，按 Ctrl+C 停止
python -m aiagent_hotspot schedule
```

Linux / macOS 下将 `.\.venv\Scripts\Activate.ps1` 换成 `source .venv/bin/activate` 即可。

退出码：`0` 成功；`1` 报告已生成但存在推送失败的渠道；`2` 配置错误；`3` 数据抓取失败；
`130` 手动中断。

## 配置

所有配置均通过环境变量或项目根目录 `.env` 提供，完整模板见 [.env.example](.env.example)。

### 板块与评分

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `CONCEPT_BOARD_CODE` | `BK0809` | 东方财富概念板块代码；留空则按名称查找 |
| `CONCEPT_BOARD_NAME` | `AI智能体` | 板块显示名；按名称查找时作为第一个候选 |
| `CONCEPT_BOARD_ALIASES` | `AI智能体,AI Agent,AIAgent,智能体` | 代码为空或查不到时依次精确匹配的名称 |
| `TOP_N` | `10` | 取热度前 N 只 |
| `WEIGHT_TURNOVER` | `0.40` | 成交额权重 |
| `WEIGHT_CHANGE` | `0.30` | 涨跌幅权重 |
| `WEIGHT_NET_INFLOW` | `0.20` | 资金净流入权重 |
| `WEIGHT_NEWS` | `0.10` | 新闻提及权重；四项之和必须为 1.0 |

### 抓取与运行

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `NEWS_PAGE_SIZE` | `100` | 每只股票取最近多少条搜索结果统计当日提及（提及数上限） |
| `MAX_NEWS_LINKS` | `2` | 每只股票附带的关键新闻链接数 |
| `NEWS_CONCURRENCY` | `8` | 新闻并发抓取数 |
| `REQUEST_TIMEOUT` | `15` | HTTP 超时（秒） |
| `HTTP_RETRIES` | `2` | 失败重试次数（网络错误、429/5xx、新浪非 JSON 响应） |
| `HTTP_BACKOFF` | `0.5` | 重试退避基数（秒，指数退避） |
| `RUN_AT` | `11:00` | 每天运行时间，北京时间 24 小时制 |
| `REPORT_DIR` | `data/reports` | 日报 JSON 保存目录 |
| `LOG_LEVEL` | `INFO` | 日志级别 |

### 推送渠道

`PUSH_CHANNELS` 留空时，自动启用已配置完整凭证的渠道；也可显式指定子集，例如
`PUSH_CHANNELS=wecom,telegram`。显式指定的渠道缺少凭证时，启动即报配置错误。

| 渠道 | 必填变量 | 可选变量 | 消息形态 |
| --- | --- | --- | --- |
| 企业微信 `wecom` | `WECOM_WEBHOOK` | — | 群机器人 Markdown，超过 4096 字节自动分片 |
| 飞书 `feishu` | `FEISHU_WEBHOOK` | `FEISHU_SECRET` | 交互卡片；配置密钥后自动加签 |
| 钉钉 `dingtalk` | `DINGTALK_WEBHOOK` | `DINGTALK_SECRET` | Markdown；配置密钥后自动加签；消息标题含关键词 `AI Agent`，也兼容关键词安全设置 |
| Telegram `telegram` | `TELEGRAM_BOT_TOKEN`、`TELEGRAM_CHAT_ID` | — | Bot `sendMessage`，HTML 模式，超长自动分片 |
| 邮件 `email` | `SMTP_HOST`、`SMTP_TO`、`SMTP_FROM` 或 `SMTP_USER` | `SMTP_PORT`、`SMTP_SECURITY`、`SMTP_USER`、`SMTP_PASSWORD` | 纯文本 + HTML 双版本；`SMTP_SECURITY` 支持 `ssl`/`starttls`/`none` |

说明：

- 各渠道在同一次运行中并发发送（`asyncio.gather`），单个渠道失败只记录错误并继续其他渠道；
  所有渠道都尝试完成后返回，任一失败则退出码为 1。
- 邮件多个收件人用英文逗号分隔；`SMTP_PORT` 未设置时按 `SMTP_SECURITY` 取默认值
  （ssl=465、starttls=587、none=25）。
- 钉钉/飞书开启加签时请把对应密钥填入 `.env`，不要提交 `.env` 到版本库。

## 评分与摘要口径

### 热度综合分

对当日板块内全部成分股，分别对四项指标做 min-max 归一化到 `0~100`：

```text
factor = (x - min) / (max - min) * 100      # 全板块该指标相同则记 0
heat   = 0.40 * 成交额 + 0.30 * 涨跌幅 + 0.20 * 资金净流入 + 0.10 * 新闻提及
```

- 归一化在当天板块成分股截面内完成，因此不同量纲的指标可以按权重直接相加，综合分范围 `0~100`。
- 全部股票得分相同或某指标方差为 0 时，该指标记 0 分，排序不受影响。
- 排序键：热度分降序 → 成交额降序 → 涨跌幅降序 → 证券代码升序，保证结果稳定可复现。
- 推送文本保留每个指标的分项得分，便于解释排名来源。

### 摘要

摘要由模板确定性生成，不依赖大模型 Key，且在所有输入组合下都保证 `len(summary) < 50`：

```text
AI智能体热股：涨10.00%，成交9.37亿，主力净流入1.64亿，当日新闻46条。
```

若板块名称过长或金额位数过多，会自动降级为更短的模板，最终兜底截断，长度始终不超过 49 个字符。

### 关键新闻

- 数据来自东方财富站内搜索，按发布时间倒序取最近 `NEWS_PAGE_SIZE` 条，只保留发布日期等于
  运行当天（北京时间）的文章，按 URL 去重。
- 先选标题中直接出现证券简称的文章，再按发布时间倒序，最多取 `MAX_NEWS_LINKS` 条。
- 当日没有新闻时，摘要显示「当日暂无新闻」，推送中显示「当日暂无相关新闻」。

## 数据来源与口径

| 数据 | 来源 | 说明 |
| --- | --- | --- |
| 板块成分股 | 东方财富数据中心 `RPT_BOARD_CONSTITUENT` | 仅取 `IS_VALID=1`，按 500 条/页翻页并去重；`BK0809` 于 2026-12-25 核对为「AI智能体」，共 202 只 |
| 行情 | 腾讯行情 `qt.gtimg.cn` | 名称、现价、涨跌幅、成交额（万元换算为元）；每批 50 只 |
| 主力净流入 | 新浪资金流 `MoneyFlow.ssi_ssfx_flzjtj` | `(超大单流入-流出) + (大单流入-流出)`；优先按返回的 `symbol` 匹配，简称兜底。新浪与东财的大单划分口径不同，数值不可直接混用 |
| 新闻 | 东方财富搜索 `search-api-web.eastmoney.com` | 当日新闻提及数与关键链接；单票失败仅降级为 0 条，不阻塞整份报告 |

运行注意：

- **11:00 是盘中快照**：A 股上午交易至 11:30，因此成交额、涨跌幅、资金流均为当日 11:00 左右
  的盘中数据，并非收盘数据。
- 调度按自然日运行（含周末与节假日），未接入交易日历；非交易日会拿到最近交易日的行情，
  新闻仍按运行当天过滤。
- 行情、资金流等核心数据源失败会重试；仍失败则中止本次运行并返回退出码 3，避免用缺失数据
  计算误导性排名。新浪批量资金流改为顺序请求以降低被限流概率，非 JSON 响应会按退避重试。
- 所有接口均为公开免费接口，可能因上游改版或限流而变化；相关端点和字段解析集中在
  `aiagent_hotspot/market.py`，便于单点维护。

## 部署与 11:00 定时运行

本项目是 **Python 定时任务**，没有 Web 端口，不通过静态站点或 Node 托管平台发布。
`python -m aiagent_hotspot schedule` 内部用固定 UTC+8 计算下一次运行时间，默认每天 11:00
执行；单次任务异常只记录日志，不会退出进程，第二天继续。同一时间只运行一个实例，避免重复推送。

### 方式一：GitHub Actions（无需服务器）

适合个人轻量使用：GitHub 在每天北京时间 11:00 启动一次临时 Runner，执行
`python -m aiagent_hotspot run`，推送到飞书后结束，不需要维护服务器。

1. 把代码推送到 GitHub 仓库的默认分支（通常是 `main`），确保包含
   [.github/workflows/daily-push.yml](.github/workflows/daily-push.yml)；`.env` 已被
   `.gitignore` 忽略，**不要**提交。
2. 打开仓库 **Settings → Secrets and variables → Actions → New repository secret**，添加：
   - `FEISHU_WEBHOOK`：飞书群机器人 Webhook 地址（必填）
   - `FEISHU_SECRET`：飞书机器人签名密钥（如果开启了签名校验则填写，未开启可不填）
3. 打开仓库 **Actions** 页面，确认 `Daily AI Agent Hotspot` 工作流已启用；可以点击
   **Run workflow** 手动跑一次验证，成功后会把日报 JSON 作为 Artifact 保留 14 天。
4. 定时规则为 `cron: "0 3 * * *"`（GitHub 使用 UTC，`03:00 UTC` = 北京时间 `11:00`），
   之后每天 11:00 自动执行。

注意事项：

- GitHub Actions 的定时任务在高峰期可能有几分钟延迟；固定在 UTC 03:00 触发，不受本地时区影响。
- 仓库长时间（约 60 天）没有提交时，GitHub 可能自动停用定时工作流，到 Actions 页面重新启用即可。
- Runner 位于海外，访问国内行情接口可能比本机慢；工作流已把 `REQUEST_TIMEOUT=25`、
  `HTTP_RETRIES=3`、`HTTP_BACKOFF=1.0` 调高。如果日志显示某个数据源持续超时，再考虑改用云服务器方案。
- 工作流只配置了飞书渠道；想推送到其他平台，在 `daily-push.yml` 的 `env` 中添加对应环境变量
  并在仓库 Secrets 中配置凭证即可。

### 方式二：Docker Compose

服务器需安装 Docker 与 Docker Compose 插件，无需开放任何端口。

```bash
# 将项目上传/克隆到服务器后，进入项目根目录
cp .env.example .env
chmod 600 .env
nano .env                         # 填入飞书 Webhook / Secret 等渠道配置

docker compose build
docker compose up -d
docker compose logs -f --tail=100
```

日志出现 `定时任务已启动：每天 11:00（北京时间）执行` 和下一次运行时间即表示部署成功。
`docker-compose.yml` 已配置：

- 容器内执行 `python -m aiagent_hotspot schedule`，按北京时间 11:00 触发；
- `restart: unless-stopped`，进程异常或服务器重启后自动恢复；
- `.env` 仅在运行时注入，不打进镜像；`.dockerignore` 排除了 `.env`、测试和样例；
- 日报 JSON 持久化在命名卷 `reports`（挂载到容器 `/app/data/reports`），重建容器不会丢失；
- 日志按 10MB × 3 份轮转，日志时间统一显示北京时间。

查看容器内已生成的日报：

```bash
docker compose exec aiagent-hotspot ls -l /app/data/reports
docker compose cp aiagent-hotspot:/app/data/reports ./data/reports
```

更新代码后重新部署：

```bash
git pull                          # 或重新上传代码
docker compose up -d --build
```

### 方式三：Linux 云服务器 + systemd（不用 Docker）

```bash
# 1. 创建专用用户与目录（以 Ubuntu/Debian 为例）
sudo useradd --system --create-home --shell /usr/sbin/nologin aiagent
sudo mkdir -p /opt/aiagent-hotspot
sudo chown -R aiagent:aiagent /opt/aiagent-hotspot

# 2. 放入项目代码并安装依赖
cd /opt/aiagent-hotspot
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 3. 配置环境变量与日报目录
cp .env.example .env
chmod 600 .env
nano .env                         # 填入推送渠道凭证
mkdir -p data/reports
chown -R aiagent:aiagent /opt/aiagent-hotspot

# 4. 安装并启动 systemd 服务
sudo cp deploy/aiagent-hotspot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now aiagent-hotspot

# 5. 查看状态与日志
sudo systemctl status aiagent-hotspot
sudo journalctl -u aiagent-hotspot -f
```

服务单元见 [deploy/aiagent-hotspot.service](deploy/aiagent-hotspot.service)，工作目录固定为
`/opt/aiagent-hotspot`，异常退出后 10 秒自动重启。修改 `.env` 后执行
`sudo systemctl restart aiagent-hotspot` 生效。

### 方式四：单次任务（cron / Windows 任务计划程序）

也可以不用常驻进程，改用系统 cron（设置 `CRON_TZ=Asia/Shanghai` 与 `0 11 * * *`）或
Windows 任务计划程序每天 11:00 调用 `python -m aiagent_hotspot run`，需自行保证工作目录正确、
环境变量已加载，并避免与常驻 `schedule` 同时启用导致重复推送。

## 示例与输出

- [examples/sample_report.md](examples/sample_report.md)：2026-12-25 真实数据试跑生成的推送文案。
- [examples/sample_report.json](examples/sample_report.json)：同一天的完整结构化日报（Top 10、
  分项得分、摘要、新闻链接、原始指标）。

每次运行都会把完整日报原子写入 `REPORT_DIR/YYYY-MM-DD-<板块代码>.json`，便于审计、重放或
二次分发；该目录默认不纳入版本库。

## 项目结构

```text
aiagent_hotspot/
  config.py         环境变量解析与渠道凭证校验
  models.py         领域模型（行情、新闻、热度分、日报）
  market.py         东方财富板块/新闻、腾讯行情、新浪资金流客户端
  scoring.py        截面归一化与加权热度分
  summarize.py      <50 字摘要
  render.py         Markdown / Telegram HTML / 邮件 HTML / 纯文本渲染与分片
  notifiers/        企业微信、飞书、钉钉、Telegram、邮件适配器与并发分发
  pipeline.py       抓取 → 打分 → 摘要 → 落盘 → 推送主流程
  scheduler.py      每天 11:00（北京时间）常驻调度
  cli.py            命令行入口
tests/              单元测试与假数据（不访问真实网络）
examples/           真实试跑样例
.github/
  workflows/
    daily-push.yml  GitHub Actions 定时任务（每天 11:00 北京时间）
deploy/
  aiagent-hotspot.service   Linux systemd 常驻服务单元
Dockerfile          容器镜像（非 root 运行，默认执行 schedule）
docker-compose.yml  容器编排：时区、重启策略、报告目录挂载、日志轮转
.dockerignore       构建上下文排除 .env / 测试 / 样例
```

## 测试

```powershell
python -m unittest discover -s tests -t . -v
```

共 98 个测试，全部使用本地假数据 / `httpx.MockTransport`，覆盖：评分归一化与排序、
摘要 50 字上限（含极端值遍历）、配置校验、板块翻页与别名查找、行情/资金流/新闻解析与重试、
长消息分片、五种推送渠道（含签名与错误分支）、主流程端到端与部分渠道失败、11:00 调度时间计算。

## 声明

本项目仅用于技术演示与信息聚合，热度分是板块内相对评分，不构成任何投资建议。
