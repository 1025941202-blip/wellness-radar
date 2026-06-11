# 养生选题库（wellness-radar）

给养生/健康类内容创作者的**信源库 + 选题库**：自动抓取国内外健康信源 → AI 打分、生成中文摘要与选题角度 → 标注**科学证据等级** → 提示**小红书风控避坑** → 结合**二十四节气**给时令选题。

零依赖：纯 Python 标准库，一台最普通的电脑/服务器就能跑，无需安装任何第三方包。

> 本项目是「个人信源搭建」方法论的养生赛道实例，完整方法论见 [docs/个人信源搭建-通用版.md](docs/个人信源搭建-通用版.md)——换两份配置文件，就能把它变成美妆/财经/育儿/任何赛道的选题库。

## 它长什么样

- **精选页**：只展示 AI 打分 ≥ 70 的内容，每条带中文摘要、推荐理由、选题角度
- **证据等级徽章**：强（权威指南/大样本研究）/ 中 / 弱（动物实验/小样本）/ 存疑——帮你过滤伪科学
- **小红书风控提示**：每条选题附「怎么讲不违规」（疗效承诺、绝对化用语、荐药等雷区的安全措辞）
- **节气时令**：内置二十四节气，选题自动借时令热点（如夏至前推清淡饮食计划）
- **养生日报**：按天聚合，每天给「最值得做的 3 个选题」
- 英文信源自动输出中文摘要，翻译白送

## 快速开始

```bash
git clone <本仓库>
cd wellness-radar
cp .env.example .env        # 填入你的 DeepSeek API key

python3 -m radar.ingest     # 抓一轮（抓信源 + AI 打分入库）
python3 -m radar.server     # 启动网站 http://127.0.0.1:8791

python3 -m radar.ingest --loop 21600   # 常驻：每 6 小时抓一轮
```

## 换成你自己的口味（核心玩法）

整个系统只有两份文件和你绑定：

1. `config/sources.json` —— 信源清单（RSS 地址列表）
2. `config/persona.md` —— 你是谁、写给谁看、关注什么、红线是什么

改完跑 `python3 -m radar.ingest --rescore`，全库按你的口味重新打分。看到不对味的内容，回去改 persona 再 rescore——两三轮就校准了。

## 页面与 API

- `/` 精选 · `/all` 全部 · `/daily` 养生日报 · `/about` 关于，均支持 `?cat=分类&q=搜索`
- `/api/items?mode=selected|all&cat=分类&q=关键词&limit=200` 返回 JSON，方便接入你自己的 Agent

## 配置项（.env）

| 变量 | 说明 |
|---|---|
| `DEEPSEEK_API_KEY` | 必填，[DeepSeek 开放平台](https://platform.deepseek.com) 申请 |
| `DEEPSEEK_MODEL` | 默认 `deepseek-v4-pro`，可换 `deepseek-v4-flash` 更省钱 |
| `PORT` | 网站端口，默认 8791 |
| `MAX_LLM_PER_RUN` | 每轮最多送多少条给 LLM，默认 150 |

运行成本参考：百条级日增量 ≈ 每月 20~60 元人民币的 LLM 调用费；抓取频率不影响成本（只有新内容才送 LLM）。

## 部署

VPS + systemd + Caddy 即可，参考 [docs/个人信源搭建-通用版.md](docs/个人信源搭建-通用版.md) 第 7 步。注意：不要在国内站点引用 Google Fonts；时间存 UTC、展示已转北京时间。

## 免责声明

本项目输出的摘要与选题由 AI 生成，仅供内容创作选题参考，不构成医疗建议；引用前请回原文核对，如有健康问题请咨询医生。

## License

MIT
