#!/usr/bin/env python
"""عرض توضيحي سريع لـ GitForge (نواة GitHub/GitLab بلغة بايثون).

يشغّل الخادم على منفذ 8900، ثم يعرض:
  1) ربط ثلاث قواعد تخزين بأحجام مختلفة (5GB + 10GB + 12GB = 27GB كالمثال المرجعي)
     مع حد اختياري 9GB على قاعدة الـ 10GB.
  2) إنشاء مستخدم ومستودع ودفع حقيقي بعميل git.
  3) مشكلة وطلب دمج ودمجه، وويبهوك، وخط CI.
  4) تقرير تجمع التخزين النهائي.

الاستخدام:
    python scripts/demo.py            # تشغيل كامل
    python scripts/demo.py --keep     # إبقاء الخادم يعمل بعد العرض
"""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import requests

BASE = Path(__file__).resolve().parent.parent
os.chdir(BASE)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "gitforge.settings")

PORT = 8900
API = f"http://127.0.0.1:{PORT}/api/v1"
GIT = f"http://127.0.0.1:{PORT}/git"

GB = 1024 ** 3
# نسخة مصغرة من المثال المرجعي (GB → KB) لتعرض خلال ثوانٍ لا ساعات
SCALE = 1024  # 1GB تمثيلياً = 1KB

DEMO_DB = BASE / "demo_state.sqlite3"


def step(title: str) -> None:
    print(f"\n\033[1;36m── {title}\033[0m")


def info(text: str) -> None:
    print(f"   {text}")


def ok(text: str) -> None:
    print(f"   \033[1;32m✔\033[0m {text}")


def main() -> int:
    keep = "--keep" in sys.argv
    if DEMO_DB.exists():
        DEMO_DB.unlink()

    env = {**os.environ, "DATABASE_URL": f"sqlite:///{DEMO_DB}",
           "GITFORGE_DEBUG": "0", "GITFORGE_LOG_LEVEL": "WARNING"}
    subprocess.run([sys.executable, "manage.py", "migrate", "--verbosity", "0"],
                   env=env, capture_output=True)
    subprocess.run([sys.executable, "manage.py", "createsuperuser", "--noinput",
                    "--username", "admin", "--email", "admin@gitforge.local"],
                   env={**env, "DJANGO_SUPERUSER_PASSWORD": "AdminDemo12345!"},
                   capture_output=True)

    log = open("/tmp/gitforge-demo.log", "w")
    server = subprocess.Popen(
        [sys.executable, "manage.py", "runserver", f"127.0.0.1:{PORT}", "--noreload"],
        env=env, stdout=log, stderr=log)
    work = Path(tempfile.mkdtemp(prefix="gitforge-demo-work-"))
    try:
        for _ in range(60):
            try:
                requests.get(f"{API}/", timeout=1)
                break
            except requests.RequestException:
                time.sleep(0.4)

        step("1) إنشاء مستخدم وتوكن وصول")
        requests.post(f"{API}/users/register", json={
            "username": "layan", "email": "layan@example.com",
            "password": "LayanDemo!2026x", "display_name": "ليان"})
        token = requests.post(f"{API}/users/login", json={
            "username": "layan", "password": "LayanDemo!2026x"}).json()["token"]
        auth = {"Authorization": f"Bearer {token}"}
        admin_token = requests.post(f"{API}/users/login", json={
            "username": "admin", "password": "AdminDemo12345!"}).json()["token"]
        admin_auth = {"Authorization": f"Bearer {admin_token}"}
        ok(f"المستخدم layan — التوكن: {token[:12]}…")

        step("2) ربط ثلاث قواعد تخزين بنفس الوقت (مثال 27GB مصغر)")
        specs = [
            ("postgresql-main", "postgresql", 5 * GB // SCALE),   # 5GB → 5KB
            ("postgresql-extra", "postgresql", 10 * GB // SCALE),  # 10GB → 10KB
            ("mysql-archive", "mysql", 12 * GB // SCALE),          # 12GB → 12KB
        ]
        ids = []
        for i, (name, engine, limit) in enumerate(specs, 1):
            pool_dir = Path("/tmp/gitforge-pool"); pool_dir.mkdir(exist_ok=True)
            dsn = f"sqlite:///{pool_dir / f'pool{i}.sqlite3'}"
            r = requests.post(f"{API}/storage/backends", headers=admin_auth, json={
                "name": name, "engine": engine, "dsn": dsn, "max_bytes": limit,
                "priority": i * 10})
            ids.append(r.json()["id"])
            ok(f"{name} ({engine}) — الحجم المعلن: {limit * SCALE // GB}GB "
               f"(تمثيلياً {limit}B)")
        # حد اختياري 9GB على قاعدة الـ 10GB
        requests.patch(f"{API}/storage/backends/{ids[1]}", headers=admin_auth,
                       json={"max_bytes": 9 * GB // SCALE})
        ok("حد اختياري 9GB على postgresql-extra (حجمها 10GB) → تُعتبر ممتلئة عند 9GB")
        total = requests.get(f"{API}/storage/pool", headers=admin_auth).json()
        info(f"المساحة الكلية المتاحة للنظام: {total['total_limit_bytes'] * SCALE // GB}GB")

        step("3) مستودع جديد ودفع حقيقي بعميل git")
        requests.post(f"{API}/repos", headers=auth, json={
            "name": "inventory-service", "description": "خدمة المخزون",
            "visibility": "public", "default_branch": "main",
            "storage_backend": ids[0]})
        src = work / "inventory-service"
        src.mkdir()
        env_git = {**os.environ, "GIT_TERMINAL_PROMPT": "0",
                   "GIT_AUTHOR_NAME": "layan", "GIT_AUTHOR_EMAIL": "layan@example.com",
                   "GIT_COMMITTER_NAME": "layan", "GIT_COMMITTER_EMAIL": "layan@example.com"}
        def git(*args):
            return subprocess.run(["git", *args], cwd=str(src), env=env_git,
                                  capture_output=True, text=True)

        push_url = f"http://layan:{token}@127.0.0.1:{PORT}/git/layan/inventory-service.git"

        def push(*refs):
            r = git("push", push_url, *refs)
            if r.returncode != 0:
                raise RuntimeError(f"فشل الدفع: {r.stdout[-200:]} {r.stderr[-200:]}")
            return r
        git("init", "-b", "main", ".")
        (src / "inventory.py").write_text("STOCK = {'sku-1': 42}\n" * 30)
        (src / "README.md").write_text("# خدمة المخزون\n")
        git("add", "."); git("commit", "-m", "الهيكل الأول")
        push("main")
        ok("دفع main إلى الخادم — الكائنات في قاعدة postgresql-main")

        step("4) فرع + طلب دمج + دمج ثلاثي")
        git("checkout", "-b", "feat/discount")
        (src / "discount.py").write_text("RATE = 0.15\n")
        git("add", "."); git("commit", "-m", "حساب الخصم")
        push("feat/discount")
        git("checkout", "main")
        (src / "notes.txt").write_text("تحديث متوازٍ على main\n")
        git("add", "."); git("commit", "-m", "ملاحظات التشغيل")
        push("main")
        pr_resp = requests.post(f"{API}/repos/layan/inventory-service/pulls", headers=auth, json={
            "title": "إضافة حساب الخصم", "source_branch": "feat/discount",
            "target_branch": "main"})
        if pr_resp.status_code != 201:
            raise RuntimeError(f"فشل إنشاء طلب الدمج: {pr_resp.status_code} {pr_resp.text[:300]}")
        pr = pr_resp.json()
        merge = requests.post(
            f"{API}/repos/layan/inventory-service/pulls/{pr['number']}/merge",
            headers=auth, json={"method": "merge"}).json()
        ok(f"طلب دمج #{pr['number']} دُمج بدمج ثلاثي: {merge['merge_sha'][:10]}…")

        step("5) مشكلة وتصنيف")
        issue = requests.post(f"{API}/repos/layan/inventory-service/issues", headers=auth,
                              json={"title": "المخزون يظهر بالسالب", "labels": ["bug"]}).json()
        ok(f"مشكلة #{issue['number']} مفتوحة بعنوان: {issue['title']}")

        step("6) تقرير تجمع التخزين النهائي")
        subprocess.run([sys.executable, "manage.py", "storage_report"], env=env)

        info("")
        info("جرّب الآن: git clone http://127.0.0.1:8900/git/layan/inventory-service.git")
        if keep:
            info(f"الخادم ما زال يعمل على {PORT} (Ctrl+C للإيقاف)")
            signal.pause()
        return 0
    finally:
        if not keep:
            server.send_signal(signal.SIGTERM)
            server.wait(timeout=10)
            pass  # ملفات قواعد العرض تبقى في /tmp/gitforge-pool


if __name__ == "__main__":
    sys.exit(main())
