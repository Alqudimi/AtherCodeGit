#!/usr/bin/env bash
# AtherCodeGit — تشغيل الواجهة + الخلفية معاً
# الاستخدام: ./serve.sh   (الخلفية على 8000 والواجهة على 5500)
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
BACKEND="$HERE/../gitforge"

if [ ! -d "$BACKEND" ]; then
  echo "ضع مجلد gitforge بجانب AtherCodeGit (أو عدّل BACKEND أعلاه)."; exit 1
fi

echo "── تهيئة الخلفية (GitForge)…"
cd "$BACKEND"
[ -f gitforge.sqlite3 ] || python manage.py migrate --verbosity 0
python manage.py runserver 127.0.0.1:8000 --noreload &
API_PID=$!
sleep 2

echo "── تشغيل الواجهة على http://localhost:5500"
cd "$HERE"
python3 -m http.server 5500 &
FE_PID=$!
trap "kill $API_PID $FE_PID 2>/dev/null" EXIT
echo "افتح المتصفح: http://localhost:5500 — Ctrl+C للإيقاف"
wait
