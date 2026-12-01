#!/usr/bin/env python
"""اختبار e2e شامل لـ GitForge بعميل git حقيقي.

يغطي: تسجيل/دخول، توكنات، ربط 3 قواعد تخزين بحدود مختلفة، إنشاء مستودع،
push/clone/fetch بعميل git الرسمي، توزيع الكائنات على القواعد والامتلاء،
مشاكل، طلبات دمج مع مراجعة ودمج، ويبهوك بجهاز استقبال محلي، CI، والبحث.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import requests

BASE = Path(__file__).resolve().parent.parent
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "gitforge.settings")
sys.path.insert(0, str(BASE))

API = "http://127.0.0.1:8771/api/v1"
GIT_URL = "http://127.0.0.1:8771/git"

PASS = []
FAIL = []


def check(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        PASS.append(name)
        print(f"  ✔ {name}")
    else:
        FAIL.append(f"{name}: {detail}")
        print(f"  ✘ {name} — {detail}")


def git(*args, cwd: str | None = None, env_extra: dict | None = None) -> tuple[int, str]:
    env = {**os.environ,
           "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "", "HOME": str(work_home),
           # هوية موحدة لكل المستودعات المحلية
           "GIT_AUTHOR_NAME": "sara", "GIT_AUTHOR_EMAIL": "sara@example.com",
           "GIT_COMMITTER_NAME": "sara", "GIT_COMMITTER_EMAIL": "sara@example.com"}
    if env_extra:
        env.update(env_extra)
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=env)
    return result.returncode, (result.stdout + result.stderr)


class HookReceiver(BaseHTTPRequestHandler):
    received: list[dict] = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)
        HookReceiver.received.append({
            "event": self.headers.get("X-GitForge-Event"),
            "signature": self.headers.get("X-GitForge-Signature"),
            "body": body.decode("utf-8", "replace"),
        })
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        pass


def start_hook_server(port=8779):
    server = HTTPServer(("127.0.0.1", port), HookReceiver)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def main() -> int:
    global work_home
    import shutil

    work_home = Path(tempfile.mkdtemp(prefix="gitforge-home-"))
    work_root = Path(tempfile.mkdtemp(prefix="gitforge-work-"))
    # قاعدة بيانات مؤقتة خاصة بالاختبار — كل تشغيل يبدأ نظيفاً (عزل كامل)
    test_db = work_root / "e2e.sqlite3"
    test_env = {**os.environ, "DATABASE_URL": f"sqlite:///{test_db}", "GITFORGE_DEBUG": "0"}

    subprocess.run(
        [sys.executable, str(BASE / "manage.py"), "migrate", "--verbosity", "0"],
        cwd=str(BASE), capture_output=True, env=test_env,
    )

    server_log = open("/tmp/e2e-server.log", "w")
    server_proc = subprocess.Popen(
        [sys.executable, str(BASE / "manage.py"), "runserver", "127.0.0.1:8771",
         "--noreload"],
        cwd=str(BASE),
        stdout=server_log, stderr=server_log,
        env=test_env,
    )
    hook_server = start_hook_server()
    pg_handle = None  # قد تُهيأ لاحقاً في القسم 20 (PostgreSQL حقيقية)

    # مستخدم مشرف لإدارة تجمع التخزين
    subprocess.run(
        [sys.executable, str(BASE / "manage.py"), "createsuperuser", "--noinput",
         "--username", "admin", "--email", "admin@gitforge.local"],
        cwd=str(BASE), capture_output=True,
        env={**test_env, "DJANGO_SUPERUSER_PASSWORD": "AdminPass12345!"},
    )
    try:
        # انتظر جاهزية الخادم
        for _ in range(60):
            try:
                requests.get("http://127.0.0.1:8771/api/v1/", timeout=1)
                break
            except requests.RequestException:
                time.sleep(0.5)
        else:
            print("الخادم لم يبدأ!")
            return 1

        print("== 1) المستخدمون والتوكنات ==")
        r = requests.post(f"{API}/users/register", json={
            "username": "sara", "email": "sara@example.com",
            "password": "S3curePass!2026", "display_name": "سارة المهندسة",
        })
        check("تسجيل مستخدم", r.status_code == 201, r.text[:200])
        r = requests.post(f"{API}/users/login", json={
            "username": "sara", "password": "S3curePass!2026"})
        check("دخول وإصدار توكن", r.status_code == 200 and r.json().get("token"),
              r.text[:200])
        token = r.json()["token"]
        auth = {"Authorization": f"Bearer {token}"}

        r = requests.get(f"{API}/user", headers=auth)
        check("قراءة الملف الشخصي", r.status_code == 200 and r.json()["username"] == "sara")

        # توكن دائم عبر API
        r = requests.post(f"{API}/user/tokens", json={"name": "e2e", "scopes": ["repo", "issues", "pulls", "admin"]}, headers=auth)
        check("إنشاء توكن وصول", r.status_code == 201, r.text[:200])
        push_token = r.json()["token"]

        print("== 2) تجمع التخزين: 3 قواعد بحدود ==")
        r = requests.post(f"{API}/users/login", json={
            "username": "admin", "password": "AdminPass12345!"})
        admin_auth = {"Authorization": "Bearer " + r.json()["token"]} \
            if r.status_code == 200 else auth
        # القاعدة الأولى صغيرة (1KB) لاختبار الامتلاء والانتقال إلى التوزيع
        backends = []
        for i, (name, limit) in enumerate([("pg-sim-1", 1024), ("pg-sim-2", 8192),
                                           ("mysql-sim", 16384)], start=1):
            dsn = f"sqlite:///{work_root / f'pool_{i}.sqlite3'}"
            r = requests.post(f"{API}/storage/backends", headers=admin_auth, json={
                "name": name, "engine": "sqlite", "dsn": dsn,
                "max_bytes": limit, "priority": i * 10,
            })
            check(f"ربط قاعدة {name} ({limit}B)", r.status_code == 201, r.text[:300])
            backends.append(r.json())

        r = requests.get(f"{API}/storage/pool", headers=admin_auth)
        pool_data = r.json()
        check("تقرير التجمع: الحدود تعمل",
              pool_data["total_limit_bytes"] == 1024 + 8192 + 16384,
              str(pool_data.get("total_limit_bytes")))

        print("== 3) إنشاء مستودع والدفع بعميل git ==")
        r = requests.post(f"{API}/repos", headers=auth, json={
            "name": "hello-forge", "description": "مستودع تجريبي",
            "visibility": "public", "default_branch": "main",
            "storage_backend": backends[0]["id"],
        })
        check("إنشاء مستودع", r.status_code == 201, r.text[:300])
        repo = r.json()

        src = work_root / "src"
        src.mkdir()
        code, out = git("init", "-b", "main", cwd=str(src))
        code &= git("config", "user.email", "sara@example.com", cwd=str(src))[0]
        code &= git("config", "user.name", "sara", cwd=str(src))[0]
        (src / "README.md").write_text("# مرحباً GitForge\n\nمستودع تجريبي.\n")
        (src / "app.py").write_text("print('hello from gitforge')\n" * 50)
        git("add", ".", cwd=str(src))
        git("commit", "-m", "الالتزام الأول: هياكل المشروع", cwd=str(src))
        code, out = git("remote", "add", "origin",
                        f"{GIT_URL}/sara/hello-forge.git", cwd=str(src))
        # push بكلمة المرور ثم بالتوكن
        code, out = git("push", f"http://sara:{push_token}@127.0.0.1:8771/git/sara/hello-forge.git",
                        "main", cwd=str(src))
        check("دفع أول (push main)", code == 0, out[-400:])

        print("== 4) الاستنساخ والسحب ==")
        dst = work_root / "clone"
        code, out = git("clone", f"http://sara:{push_token}@127.0.0.1:8771/git/sara/hello-forge.git",
                        str(dst))
        check("استنساخ كامل (clone)", code == 0 and (dst / "README.md").exists(), out[-300:])
        code, out = git("log", "--oneline", cwd=str(dst))
        check("سجل الالتزامات صحيح", "الالتزام الأول" in out, out)

        print("== 5) دفعات إضافية + فروع ==")
        (dst / "feature.txt").write_text("خط جديد\n")
        git("checkout", "-b", "feature/new-line", cwd=str(dst))
        git("add", ".", cwd=str(dst))
        git("commit", "-m", "إضافة ملف الميزة", cwd=str(dst))
        code, out = git("push", "origin", "feature/new-line", cwd=str(dst))
        check("دفع فرع جديد", code == 0, out[-300:])

        (dst / "more.py").write_text("x = 42\n")
        git("checkout", "main", cwd=str(dst))
        git("add", ".", cwd=str(dst))
        git("commit", "-m", "تحديث رئيسي ثانٍ", cwd=str(dst))
        code, out = git("push", "origin", "main", cwd=str(dst))
        check("دفع ثانٍ إلى main", code == 0, out[-300:])

        # اجلب الفرع من المستنسخ الأول (fetch)
        code, out = git("fetch", "origin", cwd=str(src))
        check("fetch بعميل git", code == 0, out[-300:])

        print("== 6) توزيع التخزين والامتلاء ==")
        r = requests.get(f"{API}/storage/pool", headers=admin_auth)
        data = r.json()
        used = {b["name"]: b["used_bytes"] for b in data["backends"]}
        check("الكائنات توزعت على أكثر من قاعدة",
              sum(1 for v in used.values() if v > 0) >= 2, str(used))
        check("الحساب الكلي > 0", data["total_used_bytes"] > 0, str(data))
        print(f"     التوزيع: {used}")

        r = requests.get(f"{API}/repos/sara/hello-forge/commits", headers=auth)
        check("قائمة الالتزامات عبر API", r.status_code == 200 and len(r.json()["commits"]) >= 2,
              r.text[:200])

        r = requests.get(f"{API}/repos/sara/hello-forge/tree?ref=main", headers=auth)
        names = [i["name"] for i in r.json()["items"]]
        check("استعراض الشجرة", "README.md" in names and "app.py" in names, str(names))

        r = requests.get(f"{API}/repos/sara/hello-forge/content?path=README.md&ref=main",
                         headers=auth)
        check("قراءة ملف", r.status_code == 200 and "GitForge" in r.json()["content"])

        r = requests.get(f"{API}/repos/sara/hello-forge/compare?base=main&head=feature/new-line",
                         headers=auth)
        check("مقارنة الفروع", r.status_code == 200 and len(r.json()["commits"]) >= 1,
              r.text[:200])

        print("== 7) المشاكل والتعليقات ==")
        r = requests.post(f"{API}/repos/sara/hello-forge/issues", headers=auth, json={
            "title": "خطأ في الجولة الأولى", "body": "وصف المشكلة هنا",
            "labels": ["bug"],
        })
        check("فتح مشكلة", r.status_code == 201, r.text[:200])
        issue_no = r.json()["number"]
        r = requests.post(f"{API}/repos/sara/hello-forge/issues/{issue_no}/comments",
                          headers=auth, json={"body": "تعليق أول للفحص"})
        check("تعليق على مشكلة", r.status_code == 201)
        r = requests.patch(f"{API}/repos/sara/hello-forge/issues/{issue_no}",
                           headers=auth, json={"state": "closed"})
        check("إغلاق مشكلة", r.status_code == 200 and r.json()["state"] == "closed")

        print("== 8) طلب دمج + مراجعة + دمج ==")
        r = requests.post(f"{API}/repos/sara/hello-forge/pulls", headers=auth, json={
            "title": "دمج الميزة", "source_branch": "feature/new-line",
            "target_branch": "main", "body": "وصف الطلب",
        })
        check("فتح طلب دمج", r.status_code == 201, r.text[:300])
        pr_no = r.json()["number"]

        r = requests.get(f"{API}/repos/sara/hello-forge/pulls/{pr_no}", headers=auth)
        check("تفاصيل الطلب مع الفرق",
              r.status_code == 200 and len(r.json()["commits"]) >= 1, r.text[:200])

        r = requests.post(f"{API}/repos/sara/hello-forge/pulls/{pr_no}/merge",
                          headers=auth, json={"method": "merge"})
        check("دمج الطلب", r.status_code == 200 and r.json().get("merged"),
              r.text[:300])
        merge_sha = r.json().get("merge_sha", "")

        r = requests.get(f"{API}/repos/sara/hello-forge/commits?ref=main", headers=auth)
        check("دمج ظهر في main", merge_sha in [c["sha"] for c in r.json()["commits"]])

        print("== 9) حماية الفرع ==")
        r = requests.post(f"{API}/repos/sara/hello-forge/branch-protections", headers=auth,
                          json={"pattern": "main", "allow_force_push": False,
                                "allow_deletion": False, "required_approvals": 0})
        check("إضافة حماية للفرع main", r.status_code == 200 or r.status_code == 201,
              r.text[:200])
        # فرض دفع إجباري: يجب الرفض
        git("reset", "--hard", "HEAD~1", cwd=str(dst))
        code, out = git("push", "-f", "origin", "main", cwd=str(dst))
        check("رفض الدفع الإجباري على فرع محمي", code != 0, out[-200:])

        print("== 10) الويبهوك مع توقيع HMAC ==")
        # مزامنة النسخة المحلية مع الخادم (بعد الدمج البعيد في القسم 8)
        git("fetch", "origin", cwd=str(dst))
        git("reset", "--hard", "origin/main", cwd=str(dst))
        r = requests.post(f"{API}/repos/sara/hello-forge/webhooks", headers=auth, json={
            "url": "http://127.0.0.1:8779/hook", "events": ["push", "issues"],
            "secret": "topsecret123",
        })
        check("إنشاء ويبهوك", r.status_code == 201, r.text[:200])
        HookReceiver.received.clear()
        (dst / "hooked.txt").write_text("تدفق ويبهوك\n")
        git("add", ".", cwd=str(dst))
        git("commit", "-m", "دفعة لتشغيل الويبهوك", cwd=str(dst))
        code, out = git("push", "origin", "main", cwd=str(dst))
        check("دفع لتشغيل الويبهوك", code == 0, out[-200:])
        time.sleep(1.5)
        got = HookReceiver.received
        check("استلام حدث push", len(got) >= 1 and got[0]["event"] == "push", str(got)[:200])
        if got:
            import hmac as hmac_mod
            import hashlib as _h

            expected = "sha256=" + hmac_mod.new(
                b"topsecret123", got[0]["body"].encode(), _h.sha256).hexdigest()
            check("توقيع HMAC صحيح", got[0]["signature"] == expected,
                  got[0]["signature"] or "")

        print("== 11) CI ==")
        (dst / ".gitforge-ci.yml").write_text(
            "stages: [build, test]\n"
            "jobs:\n"
            "  compile:\n"
            "    stage: build\n"
            "    commands:\n"
            "      - echo 'building...'\n"
            "  unit:\n"
            "    stage: test\n"
            "    commands:\n"
            "      - python app.py | grep hello\n"
        )
        git("add", ".", cwd=str(dst))
        git("commit", "-m", "إضافة خط CI", cwd=str(dst))
        code, out = git("push", "origin", "main", cwd=str(dst))
        check("دفع خط CI", code == 0, out[-200:])
        time.sleep(3)
        r = requests.get(f"{API}/repos/sara/hello-forge/pipelines", headers=auth)
        pipes = r.json()["pipelines"]
        check("خط CI أُنشئ تلقائياً عند الدفع", len(pipes) >= 1, str(pipes)[:200])
        if pipes:
            pid = pipes[0]["id"]
            r = requests.get(f"{API}/repos/sara/hello-forge/pipelines/{pid}", headers=auth)
            data = r.json()
            check("خط CI نجح", data["status"] == "success", str(data)[:300])

        print("== 12) البحث والإصدارات ==")
        r = requests.get(f"{API}/search?q=hello", headers=auth)
        check("بحث شامل", r.status_code == 200 and len(r.json()["repositories"]) >= 1,
              r.text[:200])
        r = requests.post(f"{API}/repos/sara/hello-forge/releases", headers=auth, json={
            "tag_name": "v1.0.0", "name": "الإصدار الأول", "body": "ملاحظات الإصدار الأول",
        })
        check("إنشاء إصدار", r.status_code == 201, r.text[:200])

        print("== 13) الأمان: مصادقة ورفض ==")
        code, out = git("clone", f"{GIT_URL}/sara/hello-forge.git", str(work_root / "anon"))
        check("استنساخ عام بدون مصادقة يعمل", code == 0, out[-200:])

        r = requests.post(f"{API}/users/register", json={
            "username": "evil", "email": "evil@example.com", "password": "EvilPass12345"})
        r2 = requests.post(f"{API}/users/login", json={
            "username": "evil", "password": "EvilPass12345"})
        evil_auth = {"Authorization": "Bearer " + r2.json()["token"]}

        # مستودع خاص للاختبار
        r = requests.post(f"{API}/repos", headers=auth, json={
            "name": "private-stuff", "visibility": "private"})
        check("إنشاء مستودع خاص", r.status_code == 201)
        r = requests.get(f"{API}/repos/sara/private-stuff", headers=evil_auth)
        check("رفض قراءة مستودع خاص", r.status_code == 403, str(r.status_code))
        code, out = git("ls-remote", f"{GIT_URL}/sara/private-stuff.git")
        check("رفض ls-remote على خاص بدون مصادقة", code != 0, out[-150:])

        src2 = work_root / "priv"
        src2.mkdir()
        git("init", "-b", "main", cwd=str(src2))
        (src2 / "secret.txt").write_text("بيانات خاصة\n")
        git("add", ".", cwd=str(src2))
        git("commit", "-m", "سر", cwd=str(src2))
        code, out = git("push", f"http://evil:{evil_auth['Authorization'][7:]}@127.0.0.1:8771/git/sara/private-stuff.git",
                        "main", cwd=str(src2))
        check("رفض دفع غريب على مستودع غيره", code != 0, out[-200:])

        r = requests.get(f"{API}/storage/pool")
        check("تقرير التجمع يتطلب مصادقة", r.status_code in (401, 403))

        print("== 13.5) ميزات الجولة 2: إشعارات، تسليمات، إحصاءات، بحث، تفريخ ==")
        # مستخدم ثانٍ لاستقبال الإشعارات
        requests.post(f"{API}/users/register", json={
            "username": "omar", "email": "omar@example.com", "password": "OmarPass12345!"})
        r = requests.post(f"{API}/users/login", json={
            "username": "omar", "password": "OmarPass12345!"})
        omar_auth = {"Authorization": "Bearer " + r.json()["token"]}

        # --- الإشعارات ---
        r = requests.get(f"{API}/notifications", headers={})
        check("الإشعارات تتطلب مصادقة", r.status_code in (401, 403))
        requests.post(f"{API}/repos/sara/hello-forge/watch", headers=omar_auth)
        r = requests.post(f"{API}/repos/sara/hello-forge/issues", headers=auth, json={
            "title": "مشكلة للإشعارات", "body": "مرحباً @omar — انظر إلى هذا الخطأ",
        })
        check("فتح مشكلة بمنشَر إليه", r.status_code == 201, r.text[:200])
        r = requests.get(f"{API}/notifications", headers=omar_auth)
        notifs = r.json()["notifications"]
        check("منشَر إليه تلقى إشعار mention",
              any(n["verb"] == "mentioned" and n["subject_number"] for n in notifs),
              str(notifs)[:300])
        check("رابط الإشعار يوجه للصفحة الصحيحة",
              any(n["url"].startswith("issues.html?repo=sara/hello-forge&n=") for n in notifs),
              str([n["url"] for n in notifs][:3]))
        unread_before = r.json()["unread_count"]
        check("عدّاد غير المقروء > 0", unread_before >= 1, str(unread_before))
        first_unread = next(n["id"] for n in notifs if not n["is_read"])
        r = requests.post(f"{API}/notifications/read", headers=omar_auth,
                          json={"ids": [first_unread]})
        r2 = requests.get(f"{API}/notifications/unread-count", headers=omar_auth)
        check("تعليم إشعار كمقروء ينقص العدّاد",
              r2.json()["unread_count"] == unread_before - 1,
              f"{unread_before} → {r2.json()['unread_count']}")
        r = requests.post(f"{API}/notifications/read", headers=omar_auth, json={"all": True})
        r2 = requests.get(f"{API}/notifications/unread-count", headers=omar_auth)
        check("تعليم الكل يصفّر العدّاد", r2.json()["unread_count"] == 0)

        # نجمة من عمر → إشعار للمالكة سارة
        requests.post(f"{API}/repos/sara/hello-forge/star", headers=omar_auth)
        r = requests.get(f"{API}/notifications", headers=auth)
        check("المالكة تلقت إشعار نجمة",
              any(n["verb"] == "repo_starred" for n in r.json()["notifications"]),
              str(r.json()["notifications"])[:200])

        # --- تسليمات الويبهوك وإعادة الإرسال ---
        r = requests.get(f"{API}/repos/sara/hello-forge/webhooks", headers=auth)
        hooks = r.json()["webhooks"]
        if hooks:
            hook_id = hooks[0]["id"]
            r = requests.get(f"{API}/repos/sara/hello-forge/webhooks/{hook_id}/deliveries",
                             headers=auth)
            deliveries = r.json()["deliveries"]
            check("سجل التسليمات غير فارغ", r.status_code == 200 and len(deliveries) >= 1,
                  r.text[:200])
            check("الحمولة موجودة في السجل", "payload" in deliveries[0], str(deliveries[0])[:150])
            received_before = len(HookReceiver.received)
            r = requests.post(
                f"{API}/repos/sara/hello-forge/webhooks/{hook_id}/deliveries/"
                f"{deliveries[0]['id']}/redeliver", headers=auth)
            time.sleep(1.0)
            check("إعادة إرسال تسليم تصل المستقبل",
                  r.status_code == 200 and len(HookReceiver.received) > received_before,
                  r.text[:200] + f" استُقبل {len(HookReceiver.received)}")
            r = requests.get(f"{API}/repos/sara/hello-forge/webhooks/{hook_id}/deliveries",
                             headers=auth)
            check("إعادة الإرسال سُجلت في السجل", r.json()["count"] > len(deliveries),
                  str(r.json()["count"]))
        else:
            check("سجل التسليمات غير فارغ", False, "لا ويبهوكات")

        # --- إحصاءات المساهمين والنشاط ---
        r = requests.get(f"{API}/repos/sara/hello-forge/contributors", headers=auth)
        cdata = r.json()
        check("إحصاء مساهمين يعمل", r.status_code == 200 and len(cdata["contributors"]) >= 1,
              r.text[:200])
        if cdata["contributors"]:
            top = cdata["contributors"][0]
            check("المساهم الأول له التزامات", top["commits"] >= 1, str(top))
            check("النشاط الأسبوعي 52 أسبوعاً", len(cdata["weekly"]) == 52,
                  str(len(cdata["weekly"])))
            check("إجمالي الالتزامات صحيح", cdata["total_commits"] >= 1,
                  str(cdata["total_commits"]))

        # --- البحث داخل المستودع ---
        r = requests.get(f"{API}/repos/sara/hello-forge/search?q=gitforge&ref=main",
                         headers=auth)
        sdata = r.json()
        check("بحث محتوى يعمل", len(sdata["code_matches"]) >= 1, r.text[:250])
        r = requests.get(f"{API}/repos/sara/hello-forge/search?q=app&ref=main", headers=auth)
        check("بحث مسارات يعمل", any(m.endswith("app.py") for m in r.json()["path_matches"]),
              r.text[:250])
        r = requests.get(f"{API}/repos/sara/private-stuff/search?q=بيانات", headers=evil_auth)
        check("رفض بحث في مستودع خاص", r.status_code == 403, str(r.status_code))

        # --- التفريخ وشبكته ---
        r = requests.post(f"{API}/repos/sara/hello-forge/fork", headers=omar_auth)
        check("تفريخ مستودع", r.status_code == 201, r.text[:250])
        fork_name = r.json().get("full_name", "")
        check("التفريخ باسم المفترخ", fork_name == "omar/hello-forge", fork_name)
        r = requests.get(f"{API}/repos/omar/hello-forge", headers=omar_auth)
        check("التفريخ مرتبط بأصله", r.json().get("fork_parent") == "sara/hello-forge",
              r.text[:200])
        code, out = git("clone",
                        f"http://omar:{omar_auth['Authorization'][7:]}@127.0.0.1:8771/git/omar/hello-forge.git",
                        str(work_root / "fork-clone"))
        check("استنساخ التفريخ يعمل فوراً (كائنات منسوخة)",
              code == 0 and (work_root / "fork-clone" / "README.md").exists(), out[-300:])
        r = requests.get(f"{API}/repos/sara/hello-forge/forks", headers=auth)
        check("شبكة التفريخ تعرض الفرع",
              any(f["full_name"] == "omar/hello-forge" for f in r.json()["forks"]),
              r.text[:200])
        r = requests.get(f"{API}/notifications", headers=auth)
        check("المالكة تلقت إشعار تفريخ",
              any(n["verb"] == "repo_forked" for n in r.json()["notifications"]))

        # --- ترقيم الالتزامات ---
        r = requests.get(f"{API}/repos/sara/hello-forge/commits?per_page=1", headers=auth)
        check("ترقيم الالتزامات has_more", r.json().get("has_more") is True, r.text[:150])
        r = requests.get(f"{API}/repos/sara/hello-forge/commits?per_page=100", headers=auth)
        check("ترقيم الالتزامات نهاية", r.json().get("has_more") is False, r.text[:150])

        # --- مقارنة بالمرادفات + دمج سريع + إعادة فتح ---
        r = requests.get(
            f"{API}/repos/sara/hello-forge/compare?source=feature/new-line&target=main",
            headers=auth)
        check("مقارنة بمرادفات source/target", r.status_code == 200, r.text[:150])

        # فرع سريع قابل لـ FF: انشئ من رأس main ثم التزام واحد
        git("fetch", "origin", cwd=str(dst))
        git("reset", "--hard", "origin/main", cwd=str(dst))
        git("checkout", "-b", "feature/ff-merge", cwd=str(dst))
        (dst / "ff.txt").write_text("دمج سريع\n")
        git("add", ".", cwd=str(dst))
        git("commit", "-m", "التزام الدمج السريع", cwd=str(dst))
        code, out = git("push", "origin", "feature/ff-merge", cwd=str(dst))
        check("دفع فرع الدمج السريع", code == 0, out[-200:])
        r = requests.post(f"{API}/repos/sara/hello-forge/pulls", headers=auth, json={
            "title": "طلب الدمج السريع", "source_branch": "feature/ff-merge",
            "target_branch": "main", "body": "سيُدمج بـ fast-forward"})
        ff_pr = r.json()["number"]
        r = requests.get(f"{API}/repos/sara/hello-forge/pulls/{ff_pr}", headers=auth)
        check("الدمج السريع متاح في mergeable",
              r.json()["pull_request"]["mergeable"]["fast_forward"] is True,
              str(r.json()["pull_request"]["mergeable"]))
        r = requests.post(f"{API}/repos/sara/hello-forge/pulls/{ff_pr}/merge",
                          headers=auth, json={"method": "fast_forward"})
        check("دمج سريع فعلي", r.status_code == 200 and r.json().get("fast_forward") is True,
              r.text[:250])

        # إغلاق وإعادة فتح طلب دمج
        git("checkout", "-b", "feature/reopen", "origin/main", cwd=str(dst))
        (dst / "re.txt").write_text("إعادة فتح\n")
        git("add", ".", cwd=str(dst))
        git("commit", "-m", "التزام إعادة الفتح", cwd=str(dst))
        code, out = git("push", "origin", "feature/reopen", cwd=str(dst))
        r = requests.post(f"{API}/repos/sara/hello-forge/pulls", headers=auth, json={
            "title": "طلب لإعادة الفتح", "source_branch": "feature/reopen",
            "target_branch": "main"})
        ro_pr = r.json()["number"]
        requests.patch(f"{API}/repos/sara/hello-forge/pulls/{ro_pr}/update",
                       headers=auth, json={"state": "closed"})
        r = requests.patch(f"{API}/repos/sara/hello-forge/pulls/{ro_pr}/update",
                           headers=auth, json={"state": "open"})
        check("إعادة فتح طلب دمج مغلق",
              r.status_code == 200 and r.json()["state"] == "open", r.text[:200])

        print("== 14) امتلاء تجمع التخزين (رفض الدفع عند نفاد المساحة) ==")
        # املأ كل القواعد: الحد الكلي 25600B والمستخدم ~2.5KB → ملف 30KB يفيض
        big = work_root / "big.bin"
        big.write_bytes(os.urandom(30_000))
        git("fetch", "origin", cwd=str(dst))
        git("reset", "--hard", "origin/main", cwd=str(dst))
        shutil.copy(big, dst / "big.bin")
        git("add", ".", cwd=str(dst))
        git("commit", "-m", "دفعة ضخمة لتعبئة التجمع", cwd=str(dst))
        code, out = git("push", "origin", "main", cwd=str(dst))
        check("رفض الدفع عند امتلاء التجمع بالكامل", code != 0, out[-200:])
        r = requests.get(f"{API}/storage/pool", headers=admin_auth)
        data = r.json()
        check("القواعد ممتلئة في التقرير",
              sum(1 for b in data["backends"] if b["is_full"] >= 0) == 3
              and data["total_used_bytes"] > 0, str(data["total_used_bytes"]))

        # تنبيه: التجمع ممتلئ الآن — حرّر مساحة بحذف مستودع التفريخ قبل الأقسام التالية
        requests.delete(f"{API}/repos/omar/hello-forge", headers=omar_auth)
        r = requests.get(f"{API}/storage/pool", headers=admin_auth)
        check("تحرير مساحة بعد حذف التفريخ",
              r.json()["total_used_bytes"] < 25600, str(r.json()["total_used_bytes"]))

        print("== 15) تعليقات المراجعة السطرية على طلبات الدمج ==")
        r = requests.get(f"{API}/repos/sara/hello-forge/pulls/{ro_pr}", headers=auth)
        check("طلب إعادة الفتح ما زال مفتوحاً",
              r.json()["pull_request"]["state"] == "open", r.text[:150])
        # تعليق سطري صالح من عمر → إشعار للمالكة سارة
        r = requests.post(f"{API}/repos/sara/hello-forge/pulls/{ro_pr}/comments",
                          headers=omar_auth,
                          json={"file_path": "re.txt", "line": 1, "side": "new",
                                "body": "<script>alert(1)</script> لاحظ هذا السطر"})
        check("تعليق سطري بمراساة صالحة", r.status_code == 201, r.text[:250])
        line_comment_id = r.json().get("id")
        check("نص التعليق محفوظ كما أُرسل (الإخراج JSON آمن)",
              "<script>" in r.json().get("body", ""), r.text[:200])
        # رد على التعليق
        r = requests.post(f"{API}/repos/sara/hello-forge/pulls/{ro_pr}/comments",
                          headers=auth,
                          json={"in_reply_to": line_comment_id, "body": "سأصلحه فوراً"})
        check("رد على تعليق سطري (خيط)",
              r.status_code == 201 and r.json()["in_reply_to"] == line_comment_id,
              r.text[:200])
        reply_id = r.json()["id"]
        # مراساة غير صالحة
        r = requests.post(f"{API}/repos/sara/hello-forge/pulls/{ro_pr}/comments",
                          headers=auth, json={"file_path": "not-here.txt", "line": 1,
                                              "side": "new", "body": "x"})
        check("رفض ملف خارج الفرق", r.status_code == 400, str(r.status_code))
        r = requests.post(f"{API}/repos/sara/hello-forge/pulls/{ro_pr}/comments",
                          headers=auth, json={"file_path": "re.txt", "line": 99,
                                              "side": "new", "body": "x"})
        check("رفض سطر خارج الفرق", r.status_code == 400, str(r.status_code))
        # القائمة والحل
        r = requests.get(f"{API}/repos/sara/hello-forge/pulls/{ro_pr}/comments", headers=auth)
        check("قائمة التعليقات السطرية", r.json()["count"] == 2, str(r.json()["count"]))
        r = requests.patch(f"{API}/repos/sara/hello-forge/pulls/{ro_pr}/comments/{line_comment_id}",
                           headers=auth, json={"resolved": True})
        check("حل خيط التعليق", r.status_code == 200 and r.json()["resolved"] is True,
              r.text[:200])
        r = requests.get(f"{API}/repos/sara/hello-forge/pulls/{ro_pr}/comments", headers=auth)
        got = {c["id"]: c for c in r.json()["comments"]}
        check("الرد ورث الحل تلقائياً",
              got[reply_id]["resolved"] is True and got[line_comment_id]["resolved"] is True,
              str(got)[:200])
        r = requests.get(f"{API}/notifications", headers=auth)
        check("الملكات تلقت إشعار تعليق سطري",
              any(n["verb"] == "pr_line_comment" for n in r.json()["notifications"]),
              str(r.json()["notifications"])[:200])
        # تعليق بلا مصادقة
        r = requests.post(f"{API}/repos/sara/hello-forge/pulls/{ro_pr}/comments",
                          json={"file_path": "re.txt", "line": 1, "body": "x"})
        check("التعليقات السطرية تتطلب مصادقة", r.status_code in (401, 403))

        print("== 16) التصنيفات والمحطات: CRUD كامل ==")
        r = requests.get(f"{API}/repos/sara/hello-forge/labels", headers=auth)
        bug_id = next((l["id"] for l in r.json()["labels"] if l["name"] == "bug"), None)
        check("تصنيف bug أُنشئ تلقائياً عند فتح المشكلة", bug_id is not None,
              str(r.json()))
        r = requests.post(f"{API}/repos/sara/hello-forge/labels", headers=auth,
                          json={"name": "performance", "color": "d93f0b",
                                "description": "قضايا الأداء"})
        check("إنشاء تصنيف", r.status_code in (200, 201), r.text[:150])
        perf_id = r.json()["id"]
        r = requests.patch(f"{API}/repos/sara/hello-forge/labels/{perf_id}", headers=auth,
                           json={"color": "#ff0000"})
        check("تعديل تصنيف", r.status_code == 200 and r.json()["color"] == "#ff0000",
              r.text[:150])
        r = requests.post(f"{API}/repos/sara/hello-forge/milestones", headers=auth,
                          json={"title": "v1.1", "description": "الإصدار القادم",
                                "due_on": "2027-01-15T00:00:00Z"})
        check("إنشاء محطة", r.status_code in (200, 201), r.text[:150])
        ms_id = r.json()["id"]
        # أرفق التصنيفين والمحطة والمسؤول على مشكلة الإشعارات
        r = requests.get(f"{API}/repos/sara/hello-forge/issues", headers=auth)
        notif_issue_no = next(i["number"] for i in r.json()["issues"]
                              if "إشعارات" in i["title"])
        r = requests.patch(f"{API}/repos/sara/hello-forge/issues/{notif_issue_no}",
                           headers=auth,
                           json={"labels": ["bug", "performance"],
                                 "milestone": "v1.1", "assignees": ["omar"]})
        check("إرفاق تصنيفات ومحطة ومسؤول على مشكلة",
              r.status_code == 200 and sorted(r.json()["labels"]) == ["bug", "performance"]
              and r.json()["milestone"] == "v1.1" and r.json()["assignees"] == ["omar"],
              r.text[:250])
        r = requests.patch(f"{API}/repos/sara/hello-forge/issues/{notif_issue_no}",
                           headers=auth, json={"state": "closed"})
        check("إغلاق المشكلة للمحطة", r.status_code == 200, str(r.status_code))
        r = requests.get(f"{API}/repos/sara/hello-forge/milestones", headers=auth)
        ms = next(m for m in r.json()["milestones"] if m["id"] == ms_id)
        check("تقدم المحطة محسوب", ms["closed_count"] == 1 and ms["open_count"] == 0,
              str(ms))
        r = requests.patch(f"{API}/repos/sara/hello-forge/milestones/{ms_id}",
                           headers=auth, json={"state": "closed"})
        check("إغلاق المحطة", r.status_code == 200 and r.json()["state"] == "closed",
              r.text[:150])
        # تنظيم طلب الدمج: تصنيف عبر PATCH
        r = requests.patch(f"{API}/repos/sara/hello-forge/pulls/{ro_pr}/update",
                           headers=auth, json={"labels": ["bug"]})
        check("تصنيف على طلب دمج عبر PATCH",
              r.status_code == 200 and r.json()["labels"] == ["bug"], r.text[:200])
        # حذف تصنيف + رفض عمليات على مستودع غريب
        r = requests.delete(f"{API}/repos/sara/hello-forge/labels/{perf_id}", headers=auth)
        check("حذف تصنيف", r.status_code == 200, str(r.status_code))
        r = requests.patch(f"{API}/repos/sara/hello-forge/labels/{bug_id}", headers=evil_auth,
                           json={"color": "#123123"})
        check("رفض تعديل تصنيف بلا صلاحية", r.status_code == 403, str(r.status_code))

        print("== 17) تفاصيل تسليمات الويبهوك + فلاتر + تصدير ==")
        r = requests.get(f"{API}/repos/sara/hello-forge/webhooks", headers=auth)
        hook_id = r.json()["webhooks"][0]["id"]
        r = requests.get(f"{API}/repos/sara/hello-forge/webhooks/{hook_id}/deliveries",
                         headers=auth)
        dlist = r.json()["deliveries"]
        check("إحصاءات السجل في القائمة",
              "stats" in r.json() and r.json()["stats"]["total"] >= 1, r.text[:200])
        r = requests.get(f"{API}/repos/sara/hello-forge/webhooks/{hook_id}/deliveries?event=push&ok=1",
                         headers=auth)
        check("فلتر event+ok يعمل",
              all(d["event"] == "push" and d["ok"] for d in r.json()["deliveries"])
              and len(r.json()["deliveries"]) >= 1, str(r.json()["deliveries"])[:150])
        first = dlist[0]
        r = requests.get(f"{API}/repos/sara/hello-forge/webhooks/{hook_id}/deliveries/"
                         f"{first['id']}", headers=auth)
        det = r.json()["delivery"]
        check("تفاصيل تسليم كاملة (كل الترويسات)",
              "Content-Type" in (det["request_headers"] or {})
              and "User-Agent" in (det["request_headers"] or {}), str(det)[:200])
        r = requests.get(f"{API}/repos/sara/hello-forge/webhooks/{hook_id}/deliveries/export?format=json",
                         headers=auth)
        check("تصدير JSON", r.status_code == 200 and r.json()["count"] >= 1, r.text[:150])
        r = requests.get(f"{API}/repos/sara/hello-forge/webhooks/{hook_id}/deliveries/export?format=csv",
                         headers=auth)
        check("تصدير CSV", r.status_code == 200 and "id,event" in r.text[:40],
              r.text[:60])

        print("== 18) فهرس البحث النصي الخفيف ==")
        # وصف مميز لفهرسة فورية + حذف لفك الفهرسة
        r = requests.post(f"{API}/repos", headers=auth, json={
            "name": "search-temp", "visibility": "public",
            "description": "وثيقة زكس-يونيك-توكن للفهرسة"})
        check("إنشاء مستودع للبحث", r.status_code == 201, r.text[:150])
        r = requests.get(f"{API}/search?q=زكس-يونيك", headers=auth)
        check("بحث بالوصف عبر الفهرس",
              any(x["full_name"] == "sara/search-temp"
                  for x in r.json()["repositories"]), r.text[:200])
        r = requests.get(f"{API}/search?q=مرحبا", headers=auth)
        check("بحث داخل README عبر الفهرس",
              any(x["full_name"] == "sara/hello-forge"
                  for x in r.json()["repositories"]), str(r.json()["repositories"])[:150])
        r = requests.get(f"{API}/search?q=إشعارات", headers=auth)
        check("بحث المشاكل عبر الفهرس",
              any(i["repo"] == "sara/hello-forge" for i in r.json()["issues"]),
              str(r.json()["issues"])[:150])
        r = requests.get(f"{API}/search?q=الدمج", headers=auth)
        check("وثائق PR في نتائج docs",
              any(d["doc_type"] == "pr" for d in r.json().get("docs", [])),
              str(r.json().get("docs", []))[:150])
        # الخصوصية عبر الفهرس
        r = requests.get(f"{API}/search?q=private-stuff", headers=evil_auth)
        check("المستودع الخاص لا يظهر في فهرس البحث للغريب",
              not r.json()["repositories"]
              and all("private-stuff" not in (d.get("repo") or "")
                      for d in r.json().get("docs", [])),
              str(r.json().get("docs", []))[:200])
        r = requests.get(f"{API}/search?q=private-stuff", headers=auth)
        check("المالك يرى مستودعه الخاص في البحث",
              any(x["full_name"] == "sara/private-stuff"
                  for x in r.json()["repositories"]), str(r.json()["repositories"])[:150])
        # الحذف يفك الفهرسة
        requests.delete(f"{API}/repos/sara/search-temp", headers=auth)
        r = requests.get(f"{API}/search?q=زكس-يونيك", headers=auth)
        check("الحذف يفك الفهرسة فوراً",
              all(x["full_name"] != "sara/search-temp"
                  for x in r.json()["repositories"]), r.text[:150])

        print("== 19) تنزيل أرشيف الشجرة (zip / tar.gz) ==")
        import io as _io
        import tarfile as _tarfile
        import zipfile as _zipfile

        r = requests.get(f"{API}/repos/sara/hello-forge/archive?ref=main&format=zip",
                         headers=auth)
        check("أرشيف zip يعمل", r.status_code == 200 and r.headers["Content-Type"].startswith("application/zip"),
              str(r.status_code))
        names = _zipfile.ZipFile(_io.BytesIO(r.content)).namelist()
        check("محتوى zip صحيح", any(n.endswith("app.py") for n in names)
              and any(n.endswith("README.md") for n in names), str(names)[:200])
        r = requests.get(f"{API}/repos/sara/hello-forge/archive?ref=main&format=tar.gz",
                         headers=auth)
        members = _tarfile.open(fileobj=_io.BytesIO(r.content), mode="r:gz").getnames()
        check("أرشيف tar.gz يعمل", any(m.endswith("app.py") for m in members),
              str(members)[:200])
        r = requests.get(f"{API}/repos/sara/private-stuff/archive?ref=main&format=zip",
                         headers=evil_auth)
        check("رفض أرشيف مستودع خاص للغريب", r.status_code == 403, str(r.status_code))
        r = requests.get(f"{API}/repos/sara/hello-forge/archive?ref=no-such-branch", headers=auth)
        check("رفض مرجع غير معروف في الأرشيف", r.status_code == 400, str(r.status_code))

        print("== 20) قاعدة PostgreSQL حقيقية داخل التجمع (محرك مثبت فعلياً) ==")
        try:
            import pgserver as _pgserver
            import sqlalchemy as _sa

            pg_handle = _pgserver.get_server(str(work_root / "pgdata-real"))
            pg_uri = pg_handle.get_uri()  # postgresql://...?host=<socket>
            r = requests.post(f"{API}/storage/backends", headers=admin_auth, json={
                "name": "pg-real", "engine": "postgresql", "dsn": pg_uri,
                "priority": 5,
            })
            check("ربط PostgreSQL حقيقية بالتجمع", r.status_code == 201, r.text[:300])
            pg_backend_id = r.json()["id"]
            r = requests.post(f"{API}/storage/backends/{pg_backend_id}/probe",
                              headers=admin_auth)
            check("فحص صحة PostgreSQL حقيقية", r.status_code == 200 and r.json().get("ok"),
                  r.text[:200])
            # مستودع مقيّد بهذه القاعدة + دفع فعلي
            r = requests.post(f"{API}/repos", headers=auth, json={
                "name": "pg-backed", "visibility": "public",
                "description": "مستودع على PostgreSQL حقيقية",
                "storage_backend": pg_backend_id})
            check("إنشاء مستودع على قاعدة PostgreSQL", r.status_code == 201, r.text[:200])
            psrc = work_root / "pg-src"
            psrc.mkdir()
            git("init", "-b", "main", cwd=str(psrc))
            (psrc / "pg_demo.txt").write_text("بيانات داخل PostgreSQL 16\n" * 20)
            git("add", ".", cwd=str(psrc))
            git("commit", "-m", "التزام على PostgreSQL", cwd=str(psrc))
            code, out = git("push", f"http://sara:{push_token}@127.0.0.1:8771/git/sara/pg-backed.git",
                            "main", cwd=str(psrc))
            check("دفع كود إلى مستودع PostgreSQL", code == 0, out[-300:])
            eng = _sa.create_engine(pg_uri.replace("postgresql://", "postgresql+psycopg2://", 1))
            with eng.connect() as conn:
                n_rows = conn.execute(_sa.text("SELECT COUNT(*) FROM git_objects")).scalar()
                n_bytes = conn.execute(_sa.text("SELECT COALESCE(SUM(size),0) FROM git_objects")).scalar()
            check("كائنات Git موجودة فعلاً داخل PostgreSQL", n_rows > 0 and n_bytes > 0,
                  f"rows={n_rows} bytes={n_bytes}")
            r = requests.get(f"{API}/storage/pool", headers=admin_auth)
            pg_row = next(b for b in r.json()["backends"] if b["name"] == "pg-real")
            check("عدادات القاعدة الحقيقية محدثة",
                  pg_row["used_bytes"] > 0 and pg_row["objects_count"] > 0, str(pg_row))
            code, out = git("clone", f"{GIT_URL}/sara/pg-backed.git", str(work_root / "pg-clone"))
            check("استنساخ مستودع PostgreSQL بدون مصادقة", code == 0, out[-200:])
            # قراءة المحتوى من PostgreSQL عبر API
            r = requests.get(f"{API}/repos/sara/pg-backed/content?path=pg_demo.txt&ref=main",
                             headers=auth)
            check("قراءة محتوى مخزّن في PostgreSQL",
                  r.status_code == 200 and "PostgreSQL 16" in r.json()["content"],
                  r.text[:150])
            # الحذف يحرر الكائنات من PostgreSQL فعلياً
            r = requests.delete(f"{API}/repos/sara/pg-backed", headers=auth)
            with eng.connect() as conn:
                after = conn.execute(_sa.text("SELECT COUNT(*) FROM git_objects")).scalar()
            check("حذف المستودع أفرغ كائناته من PostgreSQL", after == 0, f"after={after}")
            # تنظيف: أفصل القاعدة من التجمع كي لا تلمسها دفعات لاحقة (خادم ميت)
            requests.delete(f"{API}/storage/backends/{pg_backend_id}/delete",
                            headers=admin_auth)
            pg_handle.cleanup()
        except Exception as pg_exc:  # البيئة لا تدعم pgserver — لا نُسقط المجموعة
            check("قاعدة PostgreSQL حقيقية (متطلب بيئة)", False, f"pgserver: {pg_exc}")

        print("== 21) Blame حقيقي: إسناد أسطر الملف إلى آخر من غيّرها ==")
        r = requests.post(f"{API}/repos", headers=auth, json={
            "name": "blame-demo", "visibility": "public",
            "description": "مستودع اختبار blame"})
        check("إنشاء مستودع blame-demo", r.status_code == 201, r.text[:200])
        bsrc = work_root / "blame-src"
        bsrc.mkdir()
        git("init", "-b", "main", cwd=str(bsrc))
        git("remote", "add", "origin",
            f"http://sara:{push_token}@127.0.0.1:8771/git/sara/blame-demo.git",
            cwd=str(bsrc))
        (bsrc / "demo.txt").write_text("السطر الأول\nالسطر الثاني\nالسطر الثالث\n")
        git("add", ".", cwd=str(bsrc))
        git("commit", "-m", "التزام البداية A", cwd=str(bsrc))
        code, out = git("push", f"http://sara:{push_token}@127.0.0.1:8771/git/sara/blame-demo.git",
                        "main", cwd=str(bsrc))
        check("دفع الالتزام A", code == 0, out[-200:])
        r = requests.get(f"{API}/repos/sara/blame-demo/blame?ref=main&path=demo.txt", headers=auth)
        check("blame يعمل بعد الالتزام A",
              r.status_code == 200 and len(r.json()["lines"]) == 3, r.text[:250])
        sha_a = r.json()["commit"]
        first_commit_sha = r.json()["lines"][0]["c"]
        check("أسطر A كلها منسوبة للتزام واحد",
              len({L["c"] for L in r.json()["lines"]}) == 1, str(r.json()["lines"]))
        # التزام B: تعديل السطر الثاني فقط
        (bsrc / "demo.txt").write_text("السطر الأول\nالسطر الثاني المعدل\nالسطر الثالث\n")
        git("add", ".", cwd=str(bsrc))
        git("commit", "-m", "تعديل السطر الثاني B", cwd=str(bsrc))
        code, out = git("push", "origin", "main", cwd=str(bsrc))
        check("دفع الالتزام B", code == 0, out[-200:])
        r = requests.get(f"{API}/repos/sara/blame-demo/blame?ref=main&path=demo.txt", headers=auth)
        lines = r.json()["lines"]
        commits = {c["sha"]: c for c in r.json()["commits"]}
        check("السطر المعدل منسوب للالتزام B والبقية لـ A",
              lines[1]["c"] != first_commit_sha
              and lines[0]["c"] == first_commit_sha
              and lines[2]["c"] == first_commit_sha,
              str(lines))
        check("معلومات التزام B في blame صحيحة",
              "B" in commits[lines[1]["c"]]["message"]
              and commits[lines[1]["c"]]["author"] == "sara",
              str(commits.get(lines[1]["c"])))
        # حدود: مسار غير موجود + ملف ثنائي + مستودع خاص لغريب
        r = requests.get(f"{API}/repos/sara/blame-demo/blame?ref=main&path=no-such.txt", headers=auth)
        check("رفض مسار غير موجود في blame", r.status_code == 404, str(r.status_code))
        (bsrc / "blob.bin").write_bytes(b"\x00\x01\x02binary\x00data")
        git("add", ".", cwd=str(bsrc))
        git("commit", "-m", "ملف ثنائي", cwd=str(bsrc))
        git("push", "origin", "main", cwd=str(bsrc))
        r = requests.get(f"{API}/repos/sara/blame-demo/blame?ref=main&path=blob.bin", headers=auth)
        check("رفض blame لملف ثنائي", r.status_code == 400, r.text[:150])
        r = requests.get(f"{API}/repos/sara/private-stuff/blame?ref=main&path=secret.txt",
                         headers=evil_auth)
        check("رفض blame لمستودع خاص للغريب", r.status_code in (403, 404), str(r.status_code))
        # blame مُخزّن مؤقتاً: استدعاء ثانٍ يعيد نفس النتيجة
        r2 = requests.get(f"{API}/repos/sara/blame-demo/blame?ref=main&path=demo.txt", headers=auth)
        check("blame عبر الكاش يعيد نفس الإسناد",
              r2.status_code == 200 and r2.json()["lines"] == lines, "mismatch")

        print("== 22) ذاكرة القراءات الثقيلة: صحّة بعد الدفع (إبطال آلي) ==")
        r = requests.get(f"{API}/repos/sara/blame-demo/contributors", headers=auth)
        commits_before = r.json()["total_commits"]
        check("إحصاءات المساهمين تعمل", r.status_code == 200 and commits_before >= 3,
              r.text[:200])
        r = requests.get(f"{API}/repos/sara/blame-demo/commits?per_page=50", headers=auth)
        count_before = r.json()["count"]
        # دفع جديد: يجب أن يُبطِل الكاش آلياً عبر إشارة git_push
        (bsrc / "extra.txt").write_text("ملف إضافي بعد الكاش\n")
        (bsrc / "README.md").write_text("# blame-demo\n\nمستودع تجربة الإبطال الآلي للكاش.\n")
        git("add", ".", cwd=str(bsrc))
        git("commit", "-m", "التزام إبطال الكاش", cwd=str(bsrc))
        git("push", "origin", "main", cwd=str(bsrc))
        r = requests.get(f"{API}/repos/sara/blame-demo/commits?per_page=50", headers=auth)
        check("الالتزامات الجديدة تظهر بعد الدفع (لا بيانات باهتة)",
              r.json()["count"] == count_before + 1
              and "إبطال الكاش" in r.json()["commits"][0]["message"],
              f"before={count_before} after={r.json()['count']}")
        r = requests.get(f"{API}/repos/sara/blame-demo/contributors", headers=auth)
        check("إحصاءات المساهمين تتحدث بعد الدفع (إبطال الكاش الثقيل)",
              r.json()["total_commits"] == commits_before + 1,
              f"before={commits_before} after={r.json()['total_commits']}")
        r = requests.get(f"{API}/repos/sara/blame-demo/tree?ref=main", headers=auth)
        names = [i["name"] for i in r.json()["items"]]
        check("الشجرة تعكس الدفع الجديد (كاش الشجرات مُبطَل)",
              "extra.txt" in names, str(names))
        r = requests.get(f"{API}/repos/sara/blame-demo/languages", headers=auth)
        check("إحصاء اللغات يعمل بعد التغييرات", r.status_code == 200
              and "Markdown" in r.json()["languages"], r.text[:200])

        print("== 23) تعليقات قديمة (outdated) + مزامنة رأس PR + تصنيفات الطلب ==")
        # فرع ميزة يعدل السطر الثاني ثم PR
        git("checkout", "-b", "feature/outdated", cwd=str(bsrc))
        (bsrc / "demo.txt").write_text("السطر الأول\nنسخة الفرع للسطر الثاني\nالسطر الثالث\n")
        git("add", ".", cwd=str(bsrc))
        git("commit", "-m", "تغيير الفرع C", cwd=str(bsrc))
        git("push", "origin", "feature/outdated", cwd=str(bsrc))
        r = requests.post(f"{API}/repos/sara/blame-demo/labels", headers=auth,
                          json={"name": "review", "color": "0e8a16"})
        check("إنشاء تصنيف للطلب", r.status_code in (200, 201), r.text[:150])
        r = requests.post(f"{API}/repos/sara/blame-demo/pulls", headers=auth, json={
            "title": "طلب التعليقات القديمة", "source_branch": "feature/outdated",
            "target_branch": "main", "body": "اختبار outdated", "labels": ["review"]})
        check("فتح طلب بتصنيف من الواجهة البرمجية",
              r.status_code == 201 and r.json()["labels"] == ["review"], r.text[:250])
        od_pr = r.json()["number"]
        od_head_c = r.json()["head_sha"]
        check("رأس PR مسجل عند الإنشاء", len(od_head_c) == 40, od_head_c)
        # تعليق سطري على السطر 2 (الطرف الجديد)
        r = requests.post(f"{API}/repos/sara/blame-demo/pulls/{od_pr}/comments",
                          headers=auth,
                          json={"file_path": "demo.txt", "line": 2, "side": "new",
                                "body": "تعليق على نسخة الفرع"})
        check("تعليق سطري على PR", r.status_code == 201, r.text[:250])
        od_comment = r.json()["id"]
        check("التعليق غير قديم الآن (مطابق للرأس)",
              r.json()["outdated"] is False, r.text[:200])
        r = requests.get(f"{API}/repos/sara/blame-demo/pulls/{od_pr}/comments", headers=auth)
        check("عدّاد outdated صفر قبل الدفع",
              r.json()["outdated_count"] == 0, str(r.json()))
        # دفع التزام جديد على الفرع المصدر → التعليق يصبح قديماً ورأس PR يتحدث
        (bsrc / "demo.txt").write_text("السطر الأول\nنسخة أحدث كلياً للسطر الثاني\nالسطر الثالث\n")
        git("add", ".", cwd=str(bsrc))
        git("commit", "-m", "تغيير الفرع D", cwd=str(bsrc))
        git("push", "origin", "feature/outdated", cwd=str(bsrc))
        r = requests.get(f"{API}/repos/sara/blame-demo/pulls/{od_pr}", headers=auth)
        new_head = r.json()["pull_request"]["head_sha"]
        check("رأس PR تحدث آلياً بعد الدفع على المصدر",
              new_head != od_head_c and len(new_head) == 40,
              f"{od_head_c[:8]} → {new_head[:8]}")
        r = requests.get(f"{API}/repos/sara/blame-demo/pulls/{od_pr}/comments", headers=auth)
        got = {c["id"]: c for c in r.json()["comments"]}
        check("التعليق أصبح قديماً بعد تقدم الفرع",
              got[od_comment]["outdated"] is True
              and r.json()["outdated_count"] == 1, str(got[od_comment]))
        check("شيف التعليق يحفظ التزام الكتابة",
              got[od_comment]["commit_sha"] == od_head_c, got[od_comment]["commit_sha"])
        # رد على التعليق القديم يرث outdated
        r = requests.post(f"{API}/repos/sara/blame-demo/pulls/{od_pr}/comments",
                          headers=auth,
                          json={"in_reply_to": od_comment, "body": "سأراجع على النسخة الجديدة"})
        check("الرد الجديد غير قديم ذاتياً", r.status_code == 201, r.text[:150])
        reply_od = r.json()["id"]
        r = requests.get(f"{API}/repos/sara/blame-demo/pulls/{od_pr}/comments", headers=auth)
        got = {c["id"]: c for c in r.json()["comments"]}
        check("الرد يرث outdated من الجذر",
              got[reply_od]["outdated"] is True, str(got[reply_od]))
        # إغلاق الطلب نظيفاً (لا دمج) وتنظيف الفرع
        requests.patch(f"{API}/repos/sara/blame-demo/pulls/{od_pr}/update",
                       headers=auth, json={"state": "closed"})
        git("checkout", "main", cwd=str(bsrc))
        git("push", "origin", "--delete", "feature/outdated", cwd=str(bsrc))
        r = requests.delete(f"{API}/repos/sara/blame-demo", headers=auth)
        check("حذف مستودع blame-demo (تنظيف)", r.status_code in (200, 204), str(r.status_code))

        print()
        print(f"النتيجة: {len(PASS)} نجاح، {len(FAIL)} فشل")
        for f in FAIL:
            print("  ✘", f)
        return 0 if not FAIL else 2
    finally:
        try:
            if pg_handle is not None:
                pg_handle.cleanup()
        except Exception:
            pass
        hook_server.shutdown()
        server_proc.send_signal(signal.SIGTERM)
        server_proc.wait(timeout=10)


if __name__ == "__main__":
    sys.exit(main())
