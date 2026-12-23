"""음성 기록 도우미 (PC 로컬 전용).

대시보드 쓰기 페이지의 🎙 버튼이 이 서버를 부른다.
  POST /transcribe  녹음 파일(webm 등) → faster-whisper 받아쓰기 → {"text": ...}
  POST /organize    {"kind","text","current","today"} → claude -p 로 항목별 정리 → {"fields": {...}}
  GET  /health      상태 확인

127.0.0.1 에만 열리고, 허용된 Origin(대시보드)에서 온 요청만 받는다.
실행: pythonw pipeline/voice_server.py  (로그인 시 작업 스케줄러 'MorningVoice'가 자동 실행)
"""
import json, os, re, subprocess, sys, tempfile, threading, time, traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8770
ALLOWED_ORIGINS = {
    "https://nofaildesignoffice.github.io",
    "http://localhost:8765", "http://127.0.0.1:8765",
}
IDLE_UNLOAD_SEC = 15 * 60          # 15분 안 쓰면 GPU 메모리 반환
MAX_AUDIO = 60 * 1024 * 1024
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(ROOT, "logs", "voice.log")
os.makedirs(os.path.dirname(LOG), exist_ok=True)

# pip로 설치한 CUDA 라이브러리(nvidia-cublas-cu12, nvidia-cudnn-cu12)를 DLL 경로에 추가
def _add_cuda_dlls():
    try:
        import nvidia
        for base in nvidia.__path__:
            for sub in os.listdir(base):
                b = os.path.join(base, sub, "bin")
                if os.path.isdir(b):
                    os.add_dll_directory(b)
                    os.environ["PATH"] = b + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        pass
_add_cuda_dlls()


def log(*a):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(x) for x in a)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")
    if sys.stdout:
        try: print(line, flush=True)
        except Exception: pass


# ---------------- 받아쓰기 ----------------
_model, _model_name, _last_use = None, "", 0.0
_mlock = threading.Lock()


def get_model():
    global _model, _model_name
    if _model is None:
        from faster_whisper import WhisperModel
        try:
            _model = WhisperModel("large-v3", device="cuda", compute_type="int8_float16")
            _model_name = "large-v3 (GPU)"
        except Exception as e:
            log("GPU 로드 실패, CPU small로 대체:", e)
            _model = WhisperModel("small", device="cpu", compute_type="int8")
            _model_name = "small (CPU)"
        log("모델 로드:", _model_name)
    return _model


def _run(m, path):
    segs, _ = m.transcribe(path, language="ko", vad_filter=True, beam_size=5)
    return " ".join(s.text.strip() for s in segs).strip()


def transcribe(path):
    global _last_use, _model, _model_name
    with _mlock:
        try:
            text = _run(get_model(), path)
        except Exception as e:
            if "GPU" not in _model_name: raise
            log("GPU 받아쓰기 실패, CPU로 전환:", e)
            from faster_whisper import WhisperModel
            _model = WhisperModel("small", device="cpu", compute_type="int8"); _model_name = "small (CPU)"
            text = _run(_model, path)
        _last_use = time.time()
    return text


def idle_unloader():
    global _model
    while True:
        time.sleep(60)
        with _mlock:
            if _model is not None and time.time() - _last_use > IDLE_UNLOAD_SEC:
                _model = None
                log("유휴로 모델 해제")


# ---------------- Claude 정리 ----------------
KINDS = {
    "reading": ("독서 노트", {
        "book": "책 제목", "author": "저자", "range": "읽은 범위(장·쪽)",
        "quote": "인상 깊은 문장(말한 그대로 인용)", "body": "내용 정리 · 내 생각"}),
    "study": ("공부 노트", {
        "topic": "주제", "source": "자료(강의·책·링크)",
        "body": "배운 내용", "next": "다음에 할 것 · 궁금한 점"}),
    "diary": ("일기", {
        "mood": "오늘 기분: great|good|soso|down|bad 중 하나 또는 빈 값",
        "title": "한 줄 제목", "body": "오늘 하루", "thanks": "감사한 일"}),
    "insight": ("인사이트 기록", {
        "title": "인사이트 한 줄(핵심 깨달음을 한 문장으로)", "source": "어디서 얻었나(뉴스·책·대화·현장 등)",
        "tags": "태그(쉼표로 구분, 2~4개)", "body": "내용 · 근거", "apply": "적용할 점(사업·투자·생활)"}),
}


def organize(kind, text, current, today):
    title, fields = KINDS[kind]
    spec = "\n".join(f'- "{k}": {v}' for k, v in fields.items())
    prompt = f"""너는 사용자의 {title} 정리를 돕는다. 아래는 사용자가 말로 녹음한 내용을 받아쓴 글이다(음성 인식 오탈자가 있을 수 있다).
이 내용을 {title} 항목에 맞게 정리해서 JSON 하나만 출력해라. 설명·코드블록 없이 JSON만.

항목:
{spec}
- "date": 기록 날짜 YYYY-MM-DD. 말에 '어제' 같은 날짜 표현이 있으면 오늘({today}) 기준으로 계산, 없으면 "{today}".

규칙:
- 사용자가 말한 내용만 쓴다. 말하지 않은 사실·책 정보·감정을 지어내지 않는다. 모르면 빈 문자열.
- 음성 인식 오탈자는 문맥상 확실할 때만 고친다(책 제목·고유명사 포함).
- "음", "그러니까" 같은 군더더기를 빼고 읽기 좋게 문단을 나누되, 사용자의 말투와 생각은 그대로 살린다. 요약해서 내용을 줄이지 않는다.
- 이미 적혀 있는 값(current)이 있으면 그것을 유지하고, 새 내용은 이어 붙인다(본문은 줄바꿈 후 추가).
- 한국어로 쓴다.

current: {json.dumps(current or {}, ensure_ascii=False)}

받아쓴 내용:
\"\"\"{text}\"\"\""""
    cmd = ["claude", "-p", "--model", "sonnet", "--output-format", "text"]
    exe = "claude.cmd" if os.name == "nt" else "claude"
    cmd[0] = exe
    r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                       timeout=180, cwd=tempfile.gettempdir(),
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out = (r.stdout or "").strip()
    m = re.search(r"\{.*\}", out, re.S)
    if not m:
        raise RuntimeError(f"Claude 응답에서 JSON을 찾지 못함 (code {r.returncode}): {out[:300]} {r.stderr[:300]}")
    data = json.loads(m.group(0))
    allowed = set(fields) | {"date"}
    res = {k: str(v).strip() for k, v in data.items() if k in allowed and v is not None}
    if kind == "diary" and res.get("mood") not in ("great", "good", "soso", "down", "bad"):
        res["mood"] = (current or {}).get("mood", "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", res.get("date", "")):
        res["date"] = today
    return res


# ---------------- HTTP ----------------
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _origin_ok(self):
        o = self.headers.get("Origin")
        return o in ALLOWED_ORIGINS

    def _cors(self):
        o = self.headers.get("Origin")
        if o in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", o)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Private-Network", "true")

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204 if self._origin_ok() else 403)
        self._cors()
        self.end_headers()

    def do_GET(self):
        if not self._origin_ok():
            return self._json(403, {"error": "origin"})
        if self.path.startswith("/warmup"):
            # 녹음 시작과 동시에 모델을 미리 올려 둔다(첫 로드 약 30초)
            def _w():
                global _last_use
                with _mlock:
                    get_model(); _last_use = time.time()
            threading.Thread(target=_w, daemon=True).start()
            return self._json(200, {"ok": True})
        if self.path.startswith("/health"):
            return self._json(200, {"ok": True, "model": _model_name or "대기 중(첫 사용 시 로드)"})
        self._json(404, {"error": "not found"})

    def do_POST(self):
        if not self._origin_ok():
            return self._json(403, {"error": "origin"})
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_AUDIO:
            return self._json(400, {"error": "본문 크기 오류"})
        raw = self.rfile.read(n)
        try:
            if self.path.startswith("/transcribe"):
                ct = self.headers.get("Content-Type", "")
                ext = ".webm" if "webm" in ct else ".ogg" if "ogg" in ct else ".m4a" if "mp4" in ct else ".wav" if "wav" in ct else ".bin"
                fd, p = tempfile.mkstemp(suffix=ext)
                with os.fdopen(fd, "wb") as f: f.write(raw)
                t = time.time()
                try: text = transcribe(p)
                finally: os.remove(p)
                log(f"transcribe {n}B → {len(text)}자 {time.time()-t:.1f}s")
                return self._json(200, {"text": text, "model": _model_name})
            if self.path.startswith("/organize"):
                req = json.loads(raw.decode("utf-8"))
                kind = req.get("kind")
                if kind not in KINDS or not (req.get("text") or "").strip():
                    return self._json(400, {"error": "kind/text 필요"})
                t = time.time()
                fields = organize(kind, req["text"], req.get("current") or {}, req.get("today") or time.strftime("%Y-%m-%d"))
                log(f"organize {kind} {len(req['text'])}자 {time.time()-t:.1f}s")
                return self._json(200, {"fields": fields})
            self._json(404, {"error": "not found"})
        except Exception as e:
            log("오류:", traceback.format_exc())
            self._json(500, {"error": str(e)[:500]})


if __name__ == "__main__":
    threading.Thread(target=idle_unloader, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    log(f"음성 도우미 시작 http://127.0.0.1:{PORT}")
    srv.serve_forever()
