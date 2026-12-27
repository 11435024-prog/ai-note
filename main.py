import base64
import json
import random

import pymupdf
import requests
import streamlit as st

import story_detective
import story_love

# 要新增故事：多做一個 story_xxx.py，再加到這裡
STORIES = {"甜寵戀愛": story_love, "偵探推理": story_detective}

game = st.session_state        # 記住進度，因為每按一次按鈕程式就會從頭執行

ANALYZE = """把這份筆記整理成可以拿來複習的內容，格式：{"subject": "科目", "summary": "五到八句摘要",
"points": [{"text": "重點", "source": "筆記原句"}]}。points 列出十到十五個，每個主題都要提到。
每個重點用兩到三句完整的話說明，把筆記裡相關的原因、數字和結果寫進去，不要只照抄標題。
相同的內容合併成一點，有列出項目時要列完整。"""

QUIZ = """根據這份筆記出 COUNT 題單選題，格式：{"subject": "課名", "questions": [
{"question": "題目", "answer": "正確答案", "wrong": ["錯誤選項", "錯誤選項"],
"explain": "解析", "source": "筆記原句"}]}。錯誤選項要看起來合理，但依照筆記一定是錯的。"""


# ===== 1. 讀取檔案，連同問題傳給 Gemini =====
def open_file():
    """打開上傳的檔案，Word 和圖片會先轉成 PDF。"""
    doc = pymupdf.open(stream=file.getvalue(), filetype=file.name.split(".")[-1].lower())
    return doc if doc.is_pdf else pymupdf.open("pdf", doc.convert_to_pdf())


def ask_ai(question):
    rules = "用台灣繁體中文，只能使用筆記的內容，source 要逐字照抄筆記。只輸出一個 JSON 物件。"

    # 只把選取的頁數放進新的 PDF，檔案變小，傳送和閱讀都比較快
    doc = open_file()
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
    data = json.loads(reply["candidates"][0]["content"]["parts"][-1]["text"])
    if isinstance(data, list) and data:    # AI 有時會在外面多包一層 []，取出裡面的內容
        data = data[0]
    if "subject" not in data:
        st.error("AI 回傳的格式不對，請再按一次。")
        st.stop()
    return data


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
    """顯示劇情，並換上名字、科目和選擇影響的段落。"""
    text = text.replace("{extra}", game.extra)
    st.write(text.replace("{hero}", game.hero).replace("{subject}", game.subject))


def next_button(label, chapter):
    """按下按鈕後，前往指定的章節。"""
    if st.button(label, type="primary"):
        game.chapter = chapter
        game.after = None
        st.rerun()


def start_page():
    """選故事、輸入名字，請 AI 出題。"""
    kind = st.selectbox("選擇故事類型", list(STORIES))
    story = STORIES[kind]
    st.subheader(story.TITLE)
    hero = st.text_input("男主角的名字", story.HERO) if story.HERO else ""

    if st.button("開始故事", type="primary"):
        count = sum("options" not in c for c in story.CHAPTERS)    # 只有答題章需要題目
        data = ask_ai(QUIZ.replace("COUNT", str(count)))
        if len(data["questions"]) < count:
            st.error("題目不夠，請再試一次或增加頁數。")
            st.stop()
        for q in data["questions"]:
            q["options"] = [q["answer"]] + q["wrong"]
            random.shuffle(q["options"])
        game.kind = kind
        game.hero = hero
        game.subject = data["subject"]
        game.quiz = data["questions"]
        game.extra = ""        # 選擇章會影響的結局段落
        game.chapter = -1      # -1 是序章，0 是第一章
        game.after = None      # 作答後要顯示的結果
        st.rerun()


def story_page():
    if "quiz" not in game:
        start_page()
        return

    story = STORIES[game.kind]
    st.header(story.TITLE)

    # 序章
    if game.chapter == -1:
        say(story.PROLOGUE)
        next_button("開始", 0)
        return

    # 結局
    if game.chapter == len(story.CHAPTERS):
        say(story.ENDING)
        if st.button("重新開始"):
            del game.quiz
            st.rerun()
        return

    chapter = story.CHAPTERS[game.chapter]
    st.subheader(chapter["title"])

    # 剛作答完：成功就往下一章，失敗就再挑戰一次
    if game.after:
        say(game.after["result"])
        if game.after["ok"]:
            next_button("繼續", game.chapter + 1)
        else:
            if "explain" in game.after:
                st.error(game.after["explain"])
            next_button("再次挑戰", game.chapter)
        return

    say(chapter["text"])
    say("**" + chapter["ask"] + "**")

    if "options" in chapter:       # 選擇章：玩家決定劇情
        for option in chapter["options"]:
            if st.button(option["label"]):
                game.after = option
                game.extra = option.get("extra", game.extra)
                st.rerun()
    else:                          # 答題章：用 AI 出的題目
        number = sum("options" not in c for c in story.CHAPTERS[:game.chapter])
        q = game.quiz[number]
        choice = st.radio(q["question"], q["options"], index=None)
        if st.button("回答", type="primary") and choice:
            ok = choice == q["answer"]
            game.after = {
                "ok": ok,
                "result": chapter["right"] if ok else chapter["wrong"],
                "explain": f"你的答案：{choice}\n\n正確答案：{q['answer']}\n\n"
                           f"解析：{q['explain']}\n\n筆記原句：{q['source']}",
            }
            st.rerun()


# ===== 4. 畫面 =====
# 字體大小和行距：html 是整個網頁，stRadio 是題目選項，stButton 是按鈕
st.html("""<style>
html {font-size: 20px !important}
.stMain .stRadio label p, .stMain .stButton p {font-size: 1.15rem; line-height: 1.7}
.stMain .stRadio [role=radiogroup] {gap: 0.8rem}
</style>""")
st.title("📚 智慧筆記助手")
key = st.sidebar.text_input("Gemini 金鑰", type="password")
model = st.sidebar.selectbox("AI 模型（太忙時換另一個）",
                             ["gemini-3.5-flash-lite", "gemini-3.8-flash"])
file = st.sidebar.file_uploader("上傳筆記（PDF、Word、圖片）", type=["pdf", "docx", "jpg", "jpeg", "png"])
first = st.sidebar.number_input("從第幾頁", min_value=1, value=1)
pages = len(open_file()) if file else 1    # 總頁數
last = st.sidebar.number_input(f"到第幾頁（共 {pages} 頁）", min_value=1, max_value=pages, value=pages)
page = st.sidebar.radio("功能", ["筆記分析", "劇情闖關"])

if not (key and file):
    st.info("請先在左側貼上金鑰、上傳筆記。")
elif page == "筆記分析":
    analysis_page()
else:
    story_page()