import os
import re
import json
import time
from threading import Lock
from pathlib import Path
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
SUMMARY_DIR = BASE_DIR / "summaries"


load_dotenv(BASE_DIR / ".env")

TIMEOUT = 30                    


def env_list(name, default=""):
    value = os.environ.get(name, default)
    return [item.strip() for item in value.split(",") if item.strip()]


GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

if not GEMINI_KEY:
    raise SystemExit("GEMINI_API_KEY が .env にありません。")

from google import genai
from google.genai import types

gemini_client = genai.Client(
    api_key=GEMINI_KEY,
    http_options=types.HttpOptions(timeout=TIMEOUT * 1000)
)


CANDIDATES = [("gemini", model) for model in env_list("GEMINI_MODELS", "gemini-3.6-flash")]

if not CANDIDATES:
    raise SystemExit("使えるAIがありません。.env に GEMINI_MODELS を書いてください。")

print("使用するAI（上から順）:")
for provider, model in CANDIDATES:
    print(f"  {provider} / {model}")


state = {}
state_lock = Lock()


BLOCK_SECONDS = {
    "daily": 30 * 60,         
    "auth": 24 * 60 * 60,      
    "notfound": 24 * 60 * 60,  
    "minute": 60,
    "busy": 60,
    "other": 60,
}


class AIError(Exception):
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind
        self.message = message


class NoAIAvailable(Exception):
    pass


def classify(status, text):
    """エラーの種類を判定する。429だけで日次上限とは決めつけない。"""
    lower = text.lower()

    if status == 429 or "resource_exhausted" in lower:
        daily_words = (
            "perday", "per day", "(rpd)", "(tpd)",
            "requests per day", "tokens per day", "daily"
        )
        if any(word in lower for word in daily_words):
            return "daily"
        return "minute"

    if status in (401, 403) or ("api key" in lower and ("invalid" in lower or "not valid" in lower)):
        return "auth"

    if status == 404:
        return "notfound"

    if status in (500, 502, 503, 504):
        return "busy"

    return "other"


def call_gemini(model, prompt):
    try:
        response = gemini_client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0
            )
        )
        return response.text or "[]"
    except Exception as e:
        raise AIError(classify(getattr(e, "code", None), str(e)), str(e))


def call_model(provider, model, prompt):
    return call_gemini(model, prompt)


def block(provider, model, kind, message):
    with state_lock:
        state[(provider, model)] = {
            "until": time.time() + BLOCK_SECONDS.get(kind, 60),
            "error": f"[{kind}] {message[:200]}"
        }


def ask_ai(prompt):
    """上から順に試し、最初に成功した返答を返す。再試行は回数を限定する。"""
    for provider, model in CANDIDATES:
        with state_lock:
            until = state.get((provider, model), {}).get("until", 0)


        if until > time.time():
            continue

        retries = 0

        while True:
            try:
                text = call_model(provider, model, prompt)
                print(f"使用したモデル: {provider} / {model}")
                return text

            except AIError as e:

                if e.kind == "busy" and retries < 2:
                    retries += 1
                    time.sleep(2 * retries)
                    continue


                if e.kind == "minute" and retries < 1:
                    retries += 1
                    time.sleep(5)
                    continue

                block(provider, model, e.kind, e.message)
                print(f"{provider} / {model} が使えません（{e.kind}）: {e.message[:300]}")
                break

    raise NoAIAvailable("使えるAIがありません。")


def parse_extracts(text):
    """AIの返答から、抜き出された文章のリストを取り出す。"""

    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)

    end = text.rfind("]")
    if end == -1:
        raise ValueError("AIの返答に配列が見つかりません。")


    for match in re.finditer(r"\[", text):
        if match.start() >= end:
            break
        try:
            data = json.loads(text[match.start():end + 1])
        except json.JSONDecodeError:
            continue
        if isinstance(data, list):
            return [item for item in data if isinstance(item, str) and item]

    raise ValueError("AIの返答を配列として読めません。")


def build_segments(visitor, extracts):
    """
    観客の入力文を、「そのままの文章」と「消す文章」に分割する。
    画面に出す文章は常に観客の入力から作るので、文字が書き換わることはない。
    抜き出しが入力の中に見つからない場合は、その部分だけ無視する。
    """
    segments = []
    position = 0

    for extract in extracts:
        index = visitor.find(extract, position)

        if index == -1:
            print("入力文に見つからない抜き出しを無視しました:", extract)
            continue

        if index > position:
            segments.append({"text": visitor[position:index], "marked": False})

        segments.append({"text": extract, "marked": True})
        position = index + len(extract)

    if position < len(visitor):
        segments.append({"text": visitor[position:], "marked": False})

    return segments


class Handler(SimpleHTTPRequestHandler):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/materials":

            numbers = sorted(
                int(file.stem)
                for file in SUMMARY_DIR.glob("*.txt")
                if file.stem.isdigit()
            )
            self.send_json(numbers)

        elif self.path == "/api/status":

            now = time.time()
            with state_lock:
                rows = []
                for provider, model in CANDIDATES:
                    info = state.get((provider, model), {})
                    rows.append({
                        "provider": provider,
                        "model": model,
                        "blocked_seconds": max(0, int(info.get("until", 0) - now)),
                        "last_error": info.get("error", "")
                    })
            self.send_json(rows)

        else:
            super().do_GET()

    def do_POST(self):
        if self.path != "/api/analyze":
            self.send_error(404)
            return

        try:
            length = int(self.headers["Content-Length"])
            data = json.loads(self.rfile.read(length))

            number = int(data["number"])
            visitor = data["visitor"]

            summary_path = SUMMARY_DIR / f"{number}.txt"
            if not summary_path.is_file():
                raise ValueError("資料番号が見つかりません。")

            summary = summary_path.read_text(encoding="utf-8")


            prompt = (BASE_DIR / "prompt.txt").read_text(encoding="utf-8")
            prompt = prompt.replace("{summary}", summary).replace("{visitor}", visitor)

            try:
                text = ask_ai(prompt)
            except NoAIAvailable:
                print("すべてのAIが使えません。")
                self.send_json({"error": "もう一度お試しください"}, 503)
                return

            try:
                extracts = parse_extracts(text)
            except (json.JSONDecodeError, ValueError) as e:
                print("AIの返答を解釈できませんでした:", e, text)
                self.send_json({"error": "もう一度お試しください"}, 502)
                return

            self.send_json({"segments": build_segments(visitor, extracts)})

        except Exception as e:

            print("エラー:", e)
            self.send_json({"error": "もう一度お試しください"}, 500)


server = ThreadingHTTPServer(("127.0.0.1", 8000), Handler)
print("作品UIを起動しました: http://127.0.0.1:8000")
server.serve_forever()