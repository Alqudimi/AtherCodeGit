# AtherCodeGit

منصة استضافة Git ذاتية التشغيل بأسلوب GitHub/GitLab — واجهة عربية متعددة الصفحات فوق نواة خلفية قوية.

> A self-hosted Git hosting platform (GitHub/GitLab-style) with an Arabic-first, multi-page frontend.

**حالة التحقق:** 129/129 فحص e2e ناجح بعميل `git` حقيقي (دفع/استنساخ فعلي + PostgreSQL 16 حقيقية داخل التجمع).

## البنية

| المجلد | الوصف |
| --- | --- |
| `gitforge/` | الخلفية (اسمها الداخلي GitForge): Django + DRF + Dulwich + SQLAlchemy — كل شيء في قواعد SQL، بما فيها **كائنات Git نفسها** |
| `AtherCodeGit/` | الواجهة الأمامية متعددة الصفحات (HTML/CSS/JS نقي، ~22 صفحة، بلا إطار عمل) |

## الميزات باختصار

- **بروتوكول Git الذكي** عبر HTTP: clone / fetch / push حقيقي على `/git/<owner>/<repo>.git` فوق مخزن كائنات SQL مكتوب خصيصاً.
- **تجمع تخزين** يربط عدة قواعد بنفس الوقت (PostgreSQL / MySQL / SQL Server / SQLite / Oracle) بحدود اختيارية، توزيع تلقائي عند الامتلاء، ورفض الدفع برسالة واضحة عند امتلاء التجمع.
- مستودعات عامة/داخلية/خاصة، تعاونون، تفريخ، نجوم، موضوعات، حماية فروع بمراجعات مطلوبة، إصدارات.
- مشاكل بتصنيفات ملوّنة ومحطات (Milestones) وشريط تنظيم، وطلبات دمج بمراجعات و**تعليقات على مستوى سطر الكود بخيوط وحل** ودمج ثلاثي حقيقي.
- ويبهوك بتوقيع HMAC-SHA256 مع سجل تسليم وتصدير JSON/CSV، وCI من ملف `.gitforge-ci.yml`.
- أمان: Argon2id، توكنات وصول بنطاقات، TOTP، مفاتيح SSH، تشفير Fernet لأسرار القواعد، تحديد معدل، سجلات تدقيق.
- REST API كامل `/api/v1/…` + بحث مفهرس + تنزيل أرشيف الشجرة (zip / tar.gz).

## التشغيل السريع

```bash
# 1) الخلفية
cd gitforge
pip install -r requirements.txt
python manage.py migrate
DJANGO_SUPERUSER_PASSWORD=AdminPass12345! python manage.py createsuperuser --noinput --username admin --email admin@example.com
python manage.py runserver 0.0.0.0:8000
#    الواجهة مخدومة من الخلفية نفسها: http://localhost:8000/app/index.html

# 2) بديل: تشغيل الواجهة والخلفية معاً بسكربت واحد (الخلفية 8000، الواجهة 5500)
./AtherCodeGit/serve.sh

# 3) عرض توضيحي كامل بضغطة واحدة (خادمه الخاص على 8900)
python gitforge/scripts/demo.py

# 4) الاختبار الشامل
python gitforge/tests/test_e2e.py
```

## الأمان والمفاتيح

- `DATABASE_URL` لضبط قاعدة التحكم (الافتراضي SQLite)، و`GITHUB_*` لا علاقة له بالمشروع — لا يُخزَّن أي سر في المستودع.
- مفتاح تشفير التخزين `.encryption.key` يُولَّد تلقائياً عند أول تشغيل وهو مستثنى من المستودع عن قصد.
- التفاصيل في [`gitforge/docs/SECURITY.md`](gitforge/docs/SECURITY.md).

## التوثيق

- [`gitforge/README.md`](gitforge/README.md) — الخلفية بالتفصيل (الميزات، الجدول الكامل، أوامر الإدارة)
- [`gitforge/docs/API.md`](gitforge/docs/API.md) — مرجع REST API
- [`gitforge/docs/STORAGE_POOL.md`](gitforge/docs/STORAGE_POOL.md) — تجمع التخزين متعدد القواعد
