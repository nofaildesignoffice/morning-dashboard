# Morning Dashboard (모닝 브리핑)

개인 아침 대시보드. GitHub Pages(main 브랜치)로 서비스된다. 매일 06:30 사용자 PC의 작업 스케줄러가 `pipeline/run.sh`를 실행한다.

## 구조
| 경로 | 역할 |
|---|---|
| `index.html` | 대시보드 UI(오늘=루틴·요약 / 뉴스레터=6개 분야+리더 발언 한 페이지 / 기록=독서·공부·일기·인사이트, 브라우저 localStorage 저장). `?sample=1`이면 news/sample.json 시안 |
| `routine.json` | 사용자 루틴(사용자가 직접 관리, 편집 단계에서 수정 금지) |
| `sources.json` | 수집 출처 정본(분야별 RSS·Google News 검색어·HN·유튜브·레딧·X 계정, 출처별 "왜 보는지", 분야별 cap) |
| `pipeline/fetch.py` | 1단계 결정적 수집 → `work/<date>/candidates.json` |
| `pipeline/social.mjs` | 2단계 에고라이트로 레딧·X 수집 → `work/<date>/social.json` |
| `.claude/skills/morning-newsletter/` | 3단계 편집 스킬(선별·원문 확인·작성) → `work/<date>/draft.json` |
| `pipeline/validate.py` | 4단계 검증(URL 조작·발언 조작·중복·cap) — 실패 시 발행 차단 |
| `pipeline/publish.py` | 5단계 `news/<date>.json`, `news/index.json`, `state/seen.json`(14일 기억) 갱신 |
| `pipeline/voice_server.py` | 음성 기록 도우미(127.0.0.1:8770, 로그인 시 작업 스케줄러 `MorningVoice`가 pythonw로 실행). 쓰기 페이지 🎙 → faster-whisper large-v3(GPU, int8_float16) 받아쓰기 → `claude -p --model sonnet`으로 항목별 정리. CUDA DLL은 pip `nvidia-cublas-cu12`·`nvidia-cudnn-cu12`. 로그 `logs/voice.log` |

## 규칙
- 편집 단계는 `work/<date>/draft.json`만 쓴다. `index.html`, `routine.json`, `sources.json`, `pipeline/`은 건드리지 않는다.
- 모든 뉴스·발언 URL은 수집 단계에서 나온 URL 그대로여야 한다(validate.py가 강제).
- 수동 실행: `bash pipeline/run.sh` (이미 발행된 날 다시 만들려면 `FORCE=1 bash pipeline/run.sh`).
