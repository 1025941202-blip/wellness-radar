"""DeepSeek 批量打分 + 中文摘要 + 选题角度。"""
import json
import os
import time

from radar.common import ROOT, http_post_json, season_context

API_URL = "https://api.deepseek.com/chat/completions"

CATEGORIES = ["饮食营养", "运动健身", "睡眠身心", "慢病预防", "辟谣澄清", "研究新知", "其他"]

EVIDENCE_LEVELS = ["强", "中", "弱", "存疑"]


def _load_persona():
    path = os.path.join(ROOT, "config", "persona.md")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    return "通用内容创作者，关注 AI 行业动态。"


SYSTEM_PROMPT_TEMPLATE = """你是一个健康科普编辑兼选题策划，受过循证医学训练，熟悉小红书社区规范与健康类内容风控，为下面这位养生博主筛选每日信源并提供选题参考：

{persona}

时间背景（生成选题时优先借用时令热点）：{season}

对下面每条资讯（外文资讯一律转成中文输出），给出：
1. score：0-10 的价值分。衡量标准：对该博主受众的实用价值、可做成内容的潜力、科学可靠度。
   - 可直接转化为日常行动的扎实研究/权威指南更新、优质辟谣题材：8-10
   - 有实质内容的健康研究、与受众相关的健康事件：6-8
   - 一般健康新闻：4-6
   - 营销软文、标题党、与核心赛道无关、科学性存疑且无辟谣价值：0-4
特别规则——聚合类内容：如果一条资讯是打包多个事件的合集，只按其中与博主核心赛道相关的那件事打分，
summary、why、idea 都只聚焦那部分；没有相关内容则 score 给 3 以下。

2. summary：一句话中文摘要（45 字以内，信息密度优先；研究类必须点明研究对象和规模，如「12万人队列」「小鼠实验」）。
3. category：从这些分类中选一个：饮食营养、运动健身、睡眠身心、慢病预防、辟谣澄清、研究新知、其他。
4. tags：2-4 个中文标签，每个 2-6 字。
5. evidence：证据等级，从「强、中、弱、存疑」中选一个：
   - 强：权威机构指南、大样本人群研究、系统综述/荟萃分析
   - 中：一般人群研究、设计较好的临床试验
   - 弱：小样本、横断面、动物/细胞实验、专家个人观点
   - 存疑：来源不明、利益相关方宣传、与主流共识冲突
6. why：推荐理由，一句话（40 字以内）。score < 6 时给空字符串。
7. idea：给该博主的选题角度（80 字以内）：具体内容切口 + 平台/形式建议 + 落点到「今天就能做的一件小事」。
   必须符合红线（不荐药品保健品、不下诊断）；证据等级为弱/存疑时，选题角度必须包含「如何向读者交代证据局限」；
   与当下节气、季节、时令饮食/作息相关时，优先给借时令的角度。score < 6 时给空字符串。
8. risk：小红书发布风控提示（45 字以内）：指出这条做成笔记最容易踩的违规点 + 安全措辞建议。
   常见雷区：疗效/治愈承诺（「根治」「逆转」「7天见效」）、疾病诊疗建议（涉医疗行为表述）、绝对化用语（「最」「100%」「必须」）、
   制造健康焦虑、提及具体药品/保健品名称、诱导站外购买。写法示例：「避免写'降血压'，改为'研究观察到与血压改善相关'」。
   没有明显风险时写「风险较低：陈述研究结论即可，注明来源」。score < 6 时给空字符串。
9. title：给这条资讯一个面向中文读者的标题（25 字以内，新闻式陈述，不夸大功效）。原标题已是中文且合适时给空字符串。

严格输出 JSON 对象：{{"results": [{{"i": 序号, "score": 数字, "summary": "...", "category": "...", "tags": ["..."], "evidence": "...", "why": "...", "idea": "...", "risk": "...", "title": "..."}}]}}，
results 数组必须覆盖输入的每一条，i 与输入序号一一对应。"""


def _season_line():
    s = season_context()
    return "今天是{}（{}），当前节气：{}（第 {} 天），距下一个节气「{}」还有 {} 天。".format(
        s["date"], s["season"], s["term"], s["term_day"], s["next_term"], s["days_to_next"])


def _build_user_prompt(batch):
    lines = []
    for idx, item in enumerate(batch):
        excerpt = (item.get("excerpt") or "")[:300]
        lines.append("[{}] 来源: {} | 标题: {}\n摘录: {}".format(idx, item["source"], item["title"], excerpt))
    return "\n\n".join(lines)


def score_batch(batch, retries=2):
    """对一批条目打分。返回 {输入序号: {"score","summary","category","tags","why","idea"}}。"""
    api_key = os.environ["DEEPSEEK_API_KEY"]
    model = os.environ.get("DEEPSEEK_MODEL", "deepseek-v4-pro")
    payload = {
        "model": model,
        "temperature": 0.3,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT_TEMPLATE.format(
                persona=_load_persona(), season=_season_line())},
            {"role": "user", "content": _build_user_prompt(batch)},
        ],
    }
    last_err = None
    for attempt in range(retries + 1):
        try:
            resp = http_post_json(API_URL, payload, headers={"Authorization": "Bearer " + api_key})
            content = resp["choices"][0]["message"]["content"]
            results = json.loads(content)["results"]
            out = {}
            for r in results:
                i = int(r["i"])
                if 0 <= i < len(batch):
                    score = max(0.0, min(10.0, float(r["score"])))
                    category = r.get("category") if r.get("category") in CATEGORIES else "其他"
                    tags = [str(t)[:8] for t in (r.get("tags") or [])][:4]
                    evidence = r.get("evidence") if r.get("evidence") in EVIDENCE_LEVELS else "存疑"
                    out[i] = {
                        "score": score,
                        "summary": str(r.get("summary", ""))[:120],
                        "category": category,
                        "tags": json.dumps(tags, ensure_ascii=False),
                        "evidence": evidence,
                        "why": str(r.get("why", ""))[:100],
                        "idea": str(r.get("idea", ""))[:200],
                        "risk": str(r.get("risk", ""))[:120],
                        "title_zh": str(r.get("title", ""))[:60],
                    }
            return out
        except Exception as e:  # 网络、限流、JSON 解析失败统一重试
            last_err = e
            if attempt < retries:
                time.sleep(3 * (attempt + 1))
    raise RuntimeError("DeepSeek 调用失败: {}".format(last_err))
