# مرجع REST API v1

الأساس: `http://<host>:8000/api/v1/` — الترويسة `Authorization: Bearer gft_<token>`
(توليد التوكن: `POST /users/login` أو `POST /user/tokens`).

المسارات المتداخلة للمستودعات صيغتها `/api/v1/repos/<owner>/<repo>/…`.
المسارات العامة (بدون مصادقة): قراءة المستودعات العامة ومحتواها والمشاكل المفتوحة والبحث.

## المصادقة والمستخدم

| المسار | الوصف |
| --- | --- |
| `POST users/register` | تسجيل (اسم مستخدم + بريد + كلمة مرور ≥ 10 محارف) |
| `POST users/login` | دخول → `{"token": "gft_…", "user": {…}}` |
| `GET/PATCH user` | ملفي الشخصي |
| `POST user/password` | تغيير كلمة المرور (تحقق صحة كاملة) |
| `POST user/totp/setup` ثم `POST user/totp/verify` | تفعيل/تعطيل المصادقة الثنائية |
| `GET/POST user/ssh-keys` + `DELETE user/ssh-keys/<id>` | مفاتيح SSH (بصمة SHA256، منع التكرار) |
| `GET/POST user/tokens` + `DELETE user/tokens/<id>` | توكنات وصول بنطاقات: repo, repo:read/write/admin, issues, pulls, admin:org, ci, admin |
| `GET auth/check` | فحص التوكن الحالي |

## المنظمات

`GET/POST orgs` — `GET/PATCH/DELETE orgs/<name>` — `GET/POST/DELETE orgs/<name>/members`
أدوار الأعضاء: owner / admin / maintainer / developer / reporter / guest.
إنشاء مستودع داخل منظمة: `POST repos` مع `"org": "<name>"` (يتطلب maintainer+).

## المستودعات وGit

| المسار | الوصف |
| --- | --- |
| `GET/POST repos` | القائمة (مع `type=mine/public/all`) / إنشاء (`org`، `visibility`، `storage_backend`) |
| `GET/PATCH/DELETE repos/<o>/<r>` | التفاصيل/التعديل (admin)/الحذف الناعم + تحرير المساحة |
| `POST repos/<o>/<r>/fork` | تفريخ |
| `POST/DELETE repos/<o>/<r>/star` · `watch` | نجمة/متابعة |
| `GET/POST/DELETE repos/<o>/<r>/collaborators` | المتعاونون (admin للكتابة) |
| `GET/POST repos/<o>/<r>/branch-protections` + `DELETE …/<id>` | حماية الفروع (نمط مثل `release/*`) |
| `GET repos/<o>/<r>/branches` · `POST/DELETE branch` | الفروع (احترام الحماية) |
| `GET repos/<o>/<r>/tags` · `POST tag` | الوسوم |
| `GET repos/<o>/<r>/commits?ref=&path=` | سجل الالتزامات (ترقيم `per_page/offset`) |
| `GET repos/<o>/<r>/commits/<sha>` | تفاصيل التزام + فرق كامل |
| `GET repos/<o>/<r>/tree?ref=&path=` | استعراض شجرة |
| `GET repos/<o>/<r>/content?path=&ref=` (+`&raw=1`) | قراءة ملف (نص أو base64 أو raw) |
| `GET repos/<o>/<r>/compare?base=&head=` | مقارنة فروع: commits + unified diff + إحصاءات |
| `GET repos/<o>/<r>/languages` | إحصاء لغات تقريبي |
| `GET/POST repos/<o>/<r>/releases` | الإصدارات (ينشئ الوسم تلقائياً إن لم يوجد) |

## المشاكل

`GET/POST repos/<o>/<r>/issues` — `GET/PATCH issues/<n>` (إغلاق/فتح، وسوم، مسؤولون، محطة)
— `GET/POST issues/<n>/comments` (+ PATCH/DELETE بمعرّف) — `GET/POST labels` —
`GET/POST milestones`.

## طلبات الدمج

| المسار | الوصف |
| --- | --- |
| `GET/POST repos/<o>/<r>/pulls` | القائمة / فتح (يتطلب فرع مصدر موجوداً وصلاحية كتابة) |
| `GET pulls/<n>` | التفاصيل + المراجعات + commits + diff حي |
| `PATCH pulls/<n>` | عنوان/وصف/إغلاق/إعادة فتح |
| `POST pulls/<n>/review` | `state`: approved / changes_requested / commented |
| `POST pulls/<n>/merge` | `method`: merge (ثلاثي) أو fast_forward — يفحص المراجعات المطلوبة لحماية الفرع الهدف، ويعيد 409 عند التعارض |
| `GET pulls/<n>/compare?base=&head=` | مقارنة حية |

## الويبهوك وCI والتخزين والبحث

- `GET/POST repos/<o>/<r>/webhooks` — `GET/PATCH/DELETE …/<id>` — `POST …/<id>/test` (ping).
  الأحداث: push, issues, issue_comment, pull_request, pipeline, release, fork, star, repo.
- `GET repos/<o>/<r>/pipelines` — `GET/POST …/pipelines/trigger` — `GET …/pipelines/<id>` —
  `GET …/jobs/<id>/log`.
- `GET storage/pool` — `GET/POST storage/backends` — `GET/PATCH storage/backends/<id>` —
  `POST storage/backends/<id>/probe` — `POST storage/backends/<id>/delete`.
- `GET search?q=` — بحث في المستودعات/المستخدمين/المشاكل حسب الصلاحيات.

## بروتوكول Git (عميل git الرسمي)

```
GET  /git/<owner>/<repo>.git/info/refs?service=git-upload-pack|git-receive-pack
POST /git/<owner>/<repo>.git/git-upload-pack
POST /git/<owner>/<repo>.git/git-receive-pack
```

- القراءة للمستودعات العامة مجهولة؛ الخاص/الداخلي يتطلب Basic auth
  (اسم المستخدم + كلمة المرور أو التوكن).
- الدفع يتطلب دائماً مصادقة وصلاحية كتابة، ويحترم حماية الفروع وحجم `MAX_PUSH_SIZE`.

## ميزات الجولة 2 (إشعارات، تسليمات، إحصاءات، بحث مستودع، تفريخ حقيقي)

### الإشعارات الداخلية
| المسار | الوصف |
| --- | --- |
| `GET notifications` | قائمة إشعارات المستخدم (`?unread=1`، `?limit=`) مع `unread_count` |
| `GET notifications/unread-count` | عدد غير المقروء فقط (خفيف للشريط العلوي) |
| `POST notifications/read` | `{ids: [..]}` أو `{all: true}` لتعليم المقروء |

الأفعال المولدة تلقائياً: المنشَر إليهم `@user` في نصوص المشاكل/التعليقات/الطلبات
والمراجعات، تعيين مسؤول، فتح/إغلاق مشكلة، فتح/دمج/إغلاق/مراجعة طلب دمج،
نجمة، تفريخ، إضافة متعاون. كل إشعار يضم `url` جاهزاً لواجهة AtherCodeGit.

### تسليمات الويبهوك
| المسار | الوصف |
| --- | --- |
| `GET repos/<o>/<r>/webhooks/<id>/deliveries` | سجل مع الحمولة والترويسات الموقعة (`per_page`, `offset`, `ok=0|1`) |
| `POST repos/<o>/<r>/webhooks/<id>/deliveries/<d>/redeliver` | إعادة إرسال تسليم بنفس الحمولة (متزامن — يعيد النتيجة) |

### إحصاءات وبحث المستودع
| المسار | الوصف |
| --- | --- |
| `GET repos/<o>/<r>/contributors` | مساهمون (حسب بريد Git) بإجماليات +/− ونشاط أسبوعي 52 أسبوعاً |
| `GET repos/<o>/<r>/search?q=&ref=` | بحث المسارات + محتوى الملفات النصية (حدود أمان للأداء) |
| `GET repos/<o>/<r>/forks` | شبكة التفريخ الظاهرة لطالب العرض |
| `GET repos/<o>/<r>/commits` | أضاف `has_more` لترقيم حقيقي (`per_page`, `offset`) |

### تفريخ حقيقي
- `POST repos/<o>/<r>/fork` ينسخ الآن **كائنات Git فعلياً** إلى تجمع المفترِخ
  (بنفس قواعد الحصص والتوزيع) — الاستنساخ يعمل فوراً، والاسم يتفرّد تلقائياً
  (`name`، `name-1`، `name-2`...)، وظهر `fork_parent` كـ slug في السيريالايزر.
- `compare` يقبل المرادفات `source/target` بجانب `base/head`.

## ميزات الجولة 3 (تعليقات سطرية، تنظيم كامل، فهرس بحث، أرشيف، PostgreSQL حقيقية)

### تعليقات المراجعة السطرية على طلبات الدمج
```
GET    /api/v1/repos/<owner>/<repo>/pulls/<n>/comments          قائمة مسطحة (in_reply_to للردود)
POST   /api/v1/repos/<owner>/<repo>/pulls/<n>/comments          تعليق على سطر: file_path + line + side(new|old)
                                                                أو رد: in_reply_to + body
PATCH  /api/v1/repos/<owner>/<repo>/pulls/<n>/comments/<id>     {body} تعديل، أو {resolved: true|false} حل الخيط (الردود ترث)
DELETE /api/v1/repos/<owner>/<repo>/pulls/<n>/comments/<id>     حذف (الكاتب أو صلاحية كتابة)
```
- المراساة تتحقق فعلياً من فرق الطلب: يرفض ملفاً خارج الفرق أو سطراً خارج نطاق الـpatch (خطأ 400).
- إشعار فوري لكاتب الطلب/الأب + إرسال ويبهوك `pull_request_review_comment`.
- حقول الطلب الموسعة: `review_comments` (عدد) في كل مخرجات PR.

### التصنيفات والمحطات (CRUD كامل)
```
POST   /api/v1/repos/<owner>/<repo>/labels                      إنشاء/تحديث (name, color, description)
PATCH  /api/v1/repos/<owner>/<repo>/labels/<id>                 تعديل الاسم/اللون/الوصف
DELETE /api/v1/repos/<owner>/<repo>/labels/<id>                 حذف
POST   /api/v1/repos/<owner>/<repo>/milestones                  إنشاء (title, description, due_on)
PATCH  /api/v1/repos/<owner>/<repo>/milestones/<id>             تعديل أو {state: closed|open} إغلاق/فتح
DELETE /api/v1/repos/<owner>/<repo>/milestones/<id>             حذف
```
- قائمة المحطات تتضمن `open_count` و`closed_count` محسوبين فعلياً.
- فتح مشكلة يُنشئ التصنيفات الناقصة تلقائياً (لكاتب يملك صلاحية كتابة) بألوان من لوحة ثابتة.
- تنظيم طلبات الدمج: PATCH على `/pulls/<n>/update` يقبل `labels` و`assignees` و`milestone` بنفس منطق المشاكل.
- فلتر جديد في قائمة المشاكل: `?milestone=<title>`.

### تفاصيل تسليمات الويبهوك: فلاتر + تصدير
```
GET  /api/v1/repos/<owner>/<repo>/webhooks/<id>/deliveries
         ?event=<event>&ok=1|0&q=<نص في الحمولة أو الرد>&per_page=&offset=
         + stats: {total, ok, failed, avg_duration_ms, filtered}
GET  /api/v1/repos/<owner>/<repo>/webhooks/<id>/deliveries/<did>    تفاصيل كاملة (كل الترويسات + الرد الكامل)
GET  /api/v1/repos/<owner>/<repo>/webhooks/<id>/deliveries/export?format=json|csv   تصدير حتى 2000 صف
```

### فهرس البحث النصي الخفيف (SearchDoc)
- جدول فهرس في قاعدة التحكم يُحدَّث تلقائياً: إنشاء/تعديل مستودع أو مشكلة أو طلب دمج، وعند كل دفعة (إعادة فهرسة README).
- البحث الشامل `GET /api/v1/search?q=` صار يستعلم الفهرس بمصطلحات مترابطة (AND) مع ترتيب
  (تطابق العنوان أولاً) وملخص مقتبس، ويضيف `docs` (repo/readme/issue/pr) مع احترام
  صلاحيات المستودعات الخاصة. نتائج المستودعات تشمل الآن **الوصف وREADME** (لم تكن مدعومة).
- حذف المستودع يفك فهرسته فوراً.

### تنزيل أرشيف الشجرة
```
GET /api/v1/repos/<owner>/<repo>/archive?ref=<ref>&format=zip|tar.gz
```
مولّد فعلي من كائنات Git (بدون git CLI) بسقف أمان 300MB، مع Content-Disposition للتنزيل.

### قواعد PostgreSQL/MySQL/MSSQL حقيقية في التجمع
- محرك `postgresql` مُختبر فعلياً ضد PostgreSQL 16 حقيقية (بدفع واستنساخ وقراءة وحذف يحرر الكائنات).
- حذف مستودع يفرغ كائناته من القاعدة البعيدة فعلياً (تم التحقق بالاستعلام المباشر).
