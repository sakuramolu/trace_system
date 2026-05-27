import json
import requests
import pandas as pd
from datetime import datetime, timedelta
from sqlalchemy import create_engine, text
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
import re

# ================== 模型配置 ==================
API_KEY = "30ca5f42-db62-4022-9eb0-d1164bba8cf8"
BASE_URL = "https://ark.cn-beijing.volces.com/api/v3/chat/completions"
MODEL_NAME = "doubao-seed-1-8-251228"

HEADERS = {
    "Content-Type": "application/json; charset=utf-8",
    "Authorization": f"Bearer {API_KEY}"
}

# ================== 数据库配置 ==================
DB_URL = "postgresql+psycopg://loca_user:qlfx123@192.178.51.30:5432/localization"
engine = create_engine(DB_URL)

# ================== 时间范围 ==================
END_TIME = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
START_TIME = END_TIME - timedelta(days=1)

# ================== 文本清洗 ==================
def normalize_text(text: str) -> str:
    if not text:
        return ""
    text = str(text)
    text = text.replace("\r", " ").replace("\n", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()

# ================== LLM调用 ==================
def call_llm(prompt: str):
    payload = {
        "model": MODEL_NAME,
        "messages": [
            {"role": "system", "content": "你是专业的游戏客服质检分析模型。"},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.1
    }

    resp = requests.post(
        BASE_URL,
        headers=HEADERS,
        json=payload,
        timeout=600
    )
    resp.raise_for_status()

    return resp.json()["choices"][0]["message"]["content"].strip()

# ================== Prompt ==================
def build_prompt(body_jp, ai_reply, audit_reply, jp_reply):
    return f"""
请完成以下三个任务：

【任务1：翻译】
将以下内容翻译为中文：
- 玩家邮件（日文）
- 日本最终回复（日文）

规则：
- 游戏名「ぽちゃガチョ！」统一翻译为「肥鹅健身房」
- 不要换行
- 不要解释

【任务2：问题分类】
以“日本最终回复”为唯一正确答案标准：

规则：
- 客服回复为空 = 客服认可AI回复
- 判断AI回复是否与最终正确答案一致
- 判断客服是否修正为正确答案

分类标准：

1）知识库需更新
1-1:AI回复与最终正确回复存在明显差异，说明知识库或原标准回复需要更新

2）AI匹配错误未发现
1-2:AI回复错误，且客服未修正（客服为空或认可AI）

3）组长回复专业
2-1:AI回复错误，但客服修正为正确答案

4）术语翻译歧义
2-2:整体意思正确，但中日术语表达存在歧义

【任务3：差异说明】
说明AI回复与日本最终回复的核心差异：
- 忽略《肥鹅》和《肥鹅健身房》不一致这个差异
- 一句话
- 不评价对错
- 不重复原文
- 只说明差异点
- 不用太过于执着于找出错误，若ai回复和日本最终回复在语义上几乎一致，则说明语义无太大区别即可

----------------------

玩家邮件（日文）：
{body_jp}

AI回复：
{ai_reply}

客服回复：
{audit_reply}

日本最终回复（日文）：
{jp_reply}

----------------------

请严格输出JSON：

{{
"玩家邮件内容": "",
"日本最终回复": "",
"问题分析结果": "",
"日本修改与AI差异说明": ""
}}
""".strip()

# ================== 单条处理 ==================
def process_one(row, idx):

    body_jp = normalize_text(row.body_text)
    ai_reply = normalize_text(row.reply_zh)
    audit_reply = normalize_text(row.audit_comment)
    jp_reply = normalize_text(row.jp_fix_content)

    result_json = call_llm(
        build_prompt(body_jp, ai_reply, audit_reply, jp_reply)
    )

    result = json.loads(result_json)

    return {
        "idx": idx,
        "邮件ID": row.mail_id,
        "玩家邮件内容": normalize_text(result["玩家邮件内容"]),
        "AI回复内容": ai_reply,
        "客服回复内容": audit_reply,
        "日本最终回复": normalize_text(result["日本最终回复"]),
        "问题分析结果": result["问题分析结果"],
        "日本修改与AI差异说明": normalize_text(
            result["日本修改与AI差异说明"]
        )
    }

# ================== 主流程 ==================
def main():

    sql = text("""
        SELECT
            mail_id,
            body_text,
            reply_zh,
            audit_comment,
            jp_fix_content
        FROM maildealer_raw_ja
        WHERE mbox_no = 36
          AND updated_at BETWEEN :start AND :end
          AND jp_viewed = 'yes'
          AND jp_fix_content IS NOT NULL
        ORDER BY mail_date
    """)

    df = pd.read_sql(sql, engine, params={
        "start": START_TIME,
        "end": END_TIME
    })

    if df.empty:
        print("⚠️ 当前时间范围内没有数据")
        return

    output_path = Path("./客服质检分析结果.xlsx")

    columns = [
        "邮件ID",
        "玩家邮件内容",
        "AI回复内容",
        "客服回复内容",
        "日本最终回复",
        "问题分析结果",
        "日本修改与AI差异说明"
    ]

    print(f"🚀 并发计算 {len(df)} 条数据")

    results = []
    with ThreadPoolExecutor(max_workers=20) as executor:
        futures = [
            executor.submit(process_one, row, i)
            for i, row in enumerate(df.itertuples(index=False), start=1)
        ]

        for future in as_completed(futures):
            res = future.result()
            results.append(res)
            print(f"🧮 完成 {res['idx']}/{len(df)}")

    df_out = pd.DataFrame(
        sorted(results, key=lambda x: x["idx"])
    )[columns]

    df_out.to_excel(output_path, index=False)

    print("🎉 完成：客服质检分析结果.xlsx")

if __name__ == "__main__":
    main()