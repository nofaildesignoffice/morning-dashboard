#!/usr/bin/env bash
# 모닝 브리핑 일일 발행: 수집(코드) → 소셜(에고라이트) → 편집(Claude 스킬) → 검증(코드) → 발행(git push)
set -uo pipefail
export PATH="$PATH:/c/Users/양리건/AppData/Roaming/npm:/c/Program Files/nodejs"
export PYTHONIOENCODING=utf-8 PYTHONUTF8=1
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
KST_NOW() { TZ=UTC-9 date "$@"; }   # Git Bash엔 tz DB가 없어 Asia/Seoul 대신 POSIX 표기 사용
DATE="${1:-$(KST_NOW +%F)}"
mkdir -p logs "work/$DATE"
LOG="logs/$DATE.log"
exec > >(tee -a "$LOG") 2>&1
echo "===== $(KST_NOW '+%F %T') 모닝 브리핑 $DATE 시작 ====="

if [ -f "news/$DATE.json" ] && [ "${FORCE:-0}" != "1" ]; then echo "이미 발행됨. 종료"; exit 0; fi

git pull --rebase --autostash --quiet || echo "[warn] git pull 실패(계속 진행)"

python pipeline/fetch.py "$DATE" || { echo "[error] 수집 실패"; exit 1; }

ROOT_URL="file:///$(cygpath -m "$ROOT")/pipeline/social.mjs"
timeout 900 ego-browser nodejs -e "await import('$ROOT_URL')" || echo "[warn] 소셜 수집 실패 — 레딧·X 없이 진행"

rm -f "work/$DATE/draft.json"   # 이전 실행의 원고 재사용 방지
for attempt in 1 2; do
  echo "[edit] Claude 편집 시도 $attempt"
  timeout 2400 claude -p "morning-newsletter 스킬을 사용해 $DATE 호를 편집해. 작업 폴더는 현재 repo다. work/$DATE/draft.json을 쓰고 python pipeline/validate.py $DATE 를 통과시켜. 끝나면 분야별 건수만 한 줄로 보고해." \
    --model sonnet \
    --permission-mode acceptEdits \
    --allowedTools "Read" "Write" "Edit" "Glob" "Grep" "WebFetch" "WebSearch" "Skill" "Bash(python pipeline/validate.py:*)" "Bash(python pipeline/read.py:*)" \
    < /dev/null
  python pipeline/validate.py "$DATE" && break
  [ "$attempt" = 2 ] && { echo "[error] 검증 실패 — 발행하지 않음"; exit 1; }
done

python pipeline/publish.py "$DATE" || exit 1
git add news state
git commit --quiet -m "newsletter: $DATE" && git push --quiet && echo "[done] 발행 완료 https://nofaildesignoffice.github.io/morning-dashboard/"
