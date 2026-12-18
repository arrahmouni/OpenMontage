# النشر على YouTube وMeta (فيسبوك + إنستغرام) وTikTok

ثلاث أدوات نشر في `tools/publishers/`:

| الأداة | ماذا تفعل | الوضع الافتراضي |
|---|---|---|
| `youtube_publisher` | رفع فيديو أو Short إلى القناة | **خاص (Private)**، تحوّله أنت إلى عام من YouTube Studio |
| `meta_publisher` | Reel على إنستغرام، وReel أو فيديو على صفحة فيسبوك | فيسبوك: **مسودة**. إنستغرام: **نشر عام فوري** لأن الـ API لا يدعم المسودات |
| `tiktok_publisher` | رفع إلى TikTok | **مسودة في صندوق الوارد**، تكمّلها من تطبيق TikTok وتنشرها |

**قواعد ثابتة:**
- لا يُنشر أي فيديو دون موافقتك الصريحة في المحادثة على المنشور نفسه: الملف، والحساب، والنص، ومستوى الظهور. كل أداة ترفض العمل إذا لم يُمرَّر لها `user_approved: true`.
- لكل عميل حساباته: `sam-turizm` و`client-transport`. يجب تحديد العميل في كل عملية نشر.
- تسجيل الدخول تقوم به أنت في متصفحك. لا يرى Claude كلمات المرور، والتوكنات تُحفظ في `.secrets/social/<client>/` (مستثناة من git، ولا يقرؤها إلا حسابك على الجهاز).

---

## الإعداد مرة واحدة: تطبيق مطوّر لكل منصة

تطبيق واحد لكل منصة يكفي لكل العملاء. اكتب مفاتيحه في `.env` (الأسماء موجودة في `.env.example`).

### 1) YouTube (من Google Cloud)
1. افتح https://console.cloud.google.com وأنشئ مشروعاً جديداً (مثلاً `openmontage-publishing`). الأفضل ألا يكون مشروع مفتاح الـ TTS نفسه.
2. من **APIs & Services → Library** فعّل **YouTube Data API v3**.
3. من **OAuth consent screen** (أو Google Auth Platform):
   - User type: **External**.
   - اسم التطبيق وبريدك.
   - Scopes: `youtube.upload` و`youtube.readonly`.
   - **Test users:** أضف بريد حساب Google الذي يملك قناة كل عميل.
4. من **Credentials → Create credentials → OAuth client ID** اختر النوع **Desktop app**، ثم انسخ القيمتين:
   ```
   YOUTUBE_CLIENT_ID=...
   YOUTUBE_CLIENT_SECRET=...
   ```
5. **مهم:** ما دام التطبيق في حالة **Testing**، تنتهي صلاحية تسجيل الدخول بعد **7 أيام** وستحتاج إلى إعادة الربط. لتجنّب ذلك اضغط **Publish app**. ستظهر لك عند تسجيل الدخول رسالة «Google hasn't verified this app»؛ اضغط Advanced ثم Continue، وهذا طبيعي لتطبيق خاص بك.
6. المشاريع التي لم تراجعها Google ترفع الفيديو **خاصاً فقط**. هذا يناسب طريقتنا: تراجع الفيديو ثم تجعله عاماً من YouTube Studio. وإذا أردت لاحقاً أن ترفع الأداة فيديو عاماً مباشرة، تقدّم بطلب **YouTube API Audit** من Google.

### 2) Meta (فيسبوك + إنستغرام)
**شروط مسبقة:** حساب إنستغرام الخاص بالعميل يجب أن يكون **Business أو Creator** ومربوطاً بصفحة فيسبوك الخاصة به، وحسابك الشخصي على فيسبوك مدير (Admin) لهذه الصفحة.

1. افتح https://developers.facebook.com/apps ثم **Create app**، واختر النوع **Business** (أو Other ثم Business حسب الواجهة).
2. أضف المنتجات **Facebook Login** (أو Facebook Login for Business) و**Instagram** (Instagram API with Facebook Login).
3. من **Facebook Login → Settings → Valid OAuth Redirect URIs** أضف:
   ```
   http://localhost:8765/callback/
   ```
4. من **App settings → Basic** انسخ القيمتين:
   ```
   META_APP_ID=...
   META_APP_SECRET=...
   ```
5. اترك التطبيق في وضع **Development**. بما أنك مدير التطبيق ومدير الصفحات، يعمل النشر على صفحاتك دون مراجعة من Meta. إذا كان شخص آخر هو من سيسجّل الدخول، أضفه في **App roles** كـ Admin أو Tester.
6. الصلاحيات التي ستُطلب: `pages_show_list` و`pages_read_engagement` و`pages_manage_posts` و`business_management` و`instagram_basic` و`instagram_content_publish`.

**بديل إذا لم يعمل تسجيل الدخول عبر المتصفح:** افتح https://developers.facebook.com/tools/explorer واختر تطبيقك، ثم أضف الصلاحيات السابقة واضغط **Generate Access Token**، وبعدها شغّل الأمر مع `--paste-token` والصق التوكن (لن يظهر على الشاشة).

### 3) TikTok
1. افتح https://developers.tiktok.com ثم **Manage apps → Create app** (تحتاج حساب مطوّر، ويمكن أن يكون منفصلاً عن حساب النشر).
2. أضف المنتجات **Login Kit** (المنصة **Desktop**) و**Content Posting API**، وفعّل **Upload to TikTok** (المسودات). فعّل **Direct Post** أيضاً إذا أردته لاحقاً.
3. Redirect URI لنسخة Desktop:
   ```
   http://127.0.0.1:8765/callback/
   ```
4. Scopes: `user.info.basic` و`video.upload`، و`video.publish` للنشر المباشر فقط.
5. أرسل التطبيق للمراجعة (**Submit for review**) مع وصف قصير: «أداة داخلية لرفع فيديوهات شركتنا كمسودات». إلى أن يُقبل، تستطيع أن تضيف حسابات العملاء كـ **Target users / Sandbox** وتجرّب.
6. انسخ القيمتين:
   ```
   TIKTOK_CLIENT_KEY=...
   TIKTOK_CLIENT_SECRET=...
   ```
7. ما لم تدقّق TikTok التطبيق، يكون النشر المباشر **خاصاً (SELF_ONLY) فقط**. لذلك الوضع الافتراضي هو **المسودة**: يصل الفيديو إلى صندوق الوارد في التطبيق، فتضيف أنت الصوت الرائج والغلاف والوصف وتنشر. وهذا أفضل للوصول أصلاً.

---

## ربط حساب كل عميل (بعد تعبئة `.env`)

شغّل هذه الأوامر **بنفسك** في الطرفية من مجلد المشروع. يفتح المتصفح، فسجّل الدخول **بحساب العميل** ووافق على الصلاحيات:

```bash
.venv/bin/python scripts/social_connect.py youtube --client sam-turizm
```
```bash
.venv/bin/python scripts/social_connect.py meta --client sam-turizm --page "Şam Turizm"
```
```bash
.venv/bin/python scripts/social_connect.py tiktok --client sam-turizm
```

ولـ Syria Travel نفس الأوامر مع `--client client-transport`.
- **في YouTube:** اختر القناة الصحيحة إذا كان للحساب أكثر من قناة.
- **في Meta:** في شاشة الصلاحيات اختر **صفحة العميل وحساب إنستغرام الخاص به فقط**.
- **في TikTok:** سجّل الخروج من حساب العميل الآخر في المتصفح قبل الربط.

لمعرفة ما هو مربوط:
```bash
.venv/bin/python scripts/social_connect.py status
```

**مدد الصلاحية:**
- **YouTube:** دائم ما دام التطبيق منشوراً، و7 أيام إذا بقي في وضع Testing.
- **Meta:** توكن الصفحة لا ينتهي، إلا إذا غيّرت كلمة المرور أو أزلت الصلاحيات.
- **TikTok:** يتجدد تلقائياً لمدة سنة.

---

## كيف يتم النشر

1. بعد اعتماد النسخة النهائية من الفيديو، يجهّز Claude الوصف (يسألك عن اللغة كل مرة) ويعرض عليك: الملف، والعميل، والمنصات، والنص، ومستوى الظهور.
2. بعد موافقتك فقط يشغّل الأداة، ثم يعطيك الروابط ويسجّلها في `publish_log`.
3. تفتح أنت الروابط:
   - **YouTube Studio:** تجعل الفيديو عاماً.
   - **Meta Business Suite:** تنشر مسودة فيسبوك.
   - **تطبيق TikTok:** تكمّل المسودة وتنشرها.
