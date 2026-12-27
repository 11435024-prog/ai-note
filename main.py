# 執行方式：python3 -m streamlit run main.py
import base64
import json
import random

import pymupdf
import requests
import streamlit as st

from story import CHAPTERS, ENDING, PROLOGUE, TITLE

game = st.session_state        # 記住進度，因為每按一次按鈕程式就會從頭執行

ANALYZE = """整理這份筆記，格式：{"subject": "科目", "summary": "三到五句摘要",
"points": [{"text": "重點", "source": "筆記原句"}]}，points 列出五到十個。"""

QUIZ = """根據這份筆記出 COUNT 題單選題，格式：{"questions": [{"question": "題目",
"answer": "正確答案", "wrong": ["錯誤選項", "錯誤選項"], "explain": "解析",
"source": "筆記原句"}]}。錯誤選項要看起來合理，但依照筆記一定是錯的。"""


# ===== 1. 把 PDF 和問題傳給 Gemini =====
def ask_ai(question):
    rules = "用台灣繁體中文，只能使用筆記的內容，source 要逐字照抄筆記。只輸出 JSON。"

    # 只把選取的頁數放進新的 PDF，檔案變小，傳送和閱讀都比較快
    doc = pymupdf.open(stream=file.getvalue(), filetype="pdf")
    if first > last or first > len(doc):
        st.error("頁數選錯了，請重新設定。")
        st.stop()
    part = pymupdf.open()
    part.insert_pdf(doc, from_page=first - 1, to_page=min(last, len(doc)) - 1)
    pdf = base64.b64encode(part.tobytes(garbage=3, deflate=True)).decode()

    with st.spinner("AI 處理中，請稍候...", show_time=True):
        reply = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            headers={"x-goog-api-key": key},
            json={
                "contents": [{"parts": [
                    {"inline_data": {"mime_type": "application/pdf", "data": pdf}},
                    {"text": rules + question},
                ]}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "thinkingConfig": {"thinkingLevel": "low"},    # 少想一點，比較快
                },
            },
        ).json()
    if "error" in reply:
        st.error("AI 處理失敗：" + reply["error"]["message"])
        st.stop()
    return json.loads(reply["candidates"][0]["content"]["parts"][-1]["text"])


# ===== 2. 筆記分析 =====
def analysis_page():
    if st.button("開始分析"):
        game.result = ask_ai(ANALYZE)
    if "result" in game:
        st.subheader("科目：" + game.result["subject"])
        st.write(game.result["summary"])
        for p in game.result["points"]:
            st.write("**● " + p["text"] + "**")
            st.caption("筆記原句：" + p["source"])


# ===== 3. 劇情闖關 =====
def say(text):
    st.write(text.replace("{name}", game.hero))


def story_page():
    st.header(TITLE)

    # 還沒開始：輸入名字，請 AI 出題
    if "quiz" not in game:
        name = st.text_input("男主角的名字")
        if st.button("開始故事") and name:
            game.quiz = ask_ai(QUIZ.replace("COUNT", str(len(CHAPTERS))))["questions"]
            for q in game.quiz:
                q["options"] = [q["answer"]] + q["wrong"]
                random.shuffle(q["options"])
            game.hero = name
            game.chapter = 0
            game.before = PROLOGUE       # 顯示在這一章前面的劇情
            st.rerun()
        return

    say(game.before)

    # 全部答完：結局
    if game.chapter == len(CHAPTERS):
        say(ENDING)
        if st.button("重新開始"):
            del game.quiz
            st.rerun()
        return

    # 目前這一章：劇情＋題目
    chapter = CHAPTERS[game.chapter]
    q = game.quiz[game.chapter]
    st.subheader(chapter["title"])
    say(chapter["text"])
    choice = st.radio(q["question"], q["options"], index=None)
    if st.button("回答") and choice:
        if choice == q["answer"]:
            game.before = chapter["right"]
            game.chapter += 1
            st.rerun()
        say(chapter["wrong"])
        st.error("答錯了，再選一次！解析：" + q["explain"])
        st.caption("筆記原句：" + q["source"])


# ===== 4. 畫面 =====
st.title("📚 智慧筆記助手")
key = st.sidebar.text_input("Gemini 金鑰", type="password")
model = st.sidebar.selectbox("AI 模型（太忙時換另一個）",
                             ["gemini-3.5-flash", "gemini-3.1-flash-lite"])
file = st.sidebar.file_uploader("上傳 PDF 筆記", type=["pdf"])
first = st.sidebar.number_input("從第幾頁", min_value=1, value=1)
last = st.sidebar.number_input("到第幾頁", min_value=1, value=5)
page = st.sidebar.radio("功能", ["筆記分析", "劇情闖關"])

if not (key and file):
    st.info("請先在左側貼上金鑰、上傳 PDF。")
elif page == "筆記分析":
    analysis_page()
else:
    story_page()
