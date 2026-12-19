# بطاقة الختام الموحّدة — Şam Turizm End Card

هذه هي **نهاية كل فيديوهات Şam Turizm** من الآن (اعتمدها Şam Turizm في 18 ديسمبر 2026). لا تصمّم نهاية جديدة لكل فيديو: استخدم أحد هذه الملفات كما هو.

## الملفات الجاهزة

| الملف | المقاس | لغة جملة الدعوة |
|---|---|---|
| `endcard-vertical-tr.mp4` | 1080×1920 (ريلز / تيك توك / شورتس) | تركي: «Yerinizi şimdi ayırtın» + «WhatsApp'tan yazın» |
| `endcard-vertical-ar.mp4` | 1080×1920 | عربي: «احجز رحلتك الآن» + «راسلنا على واتساب» |
| `endcard-landscape-tr.mp4` | 1920×1080 (يوتيوب / الموقع) | تركي |
| `endcard-landscape-ar.mp4` | 1920×1080 | عربي |
| `*.png` | نفس المقاسات | لقطة ثابتة للإطار الأخير (للصور والمنشورات الثابتة) |

- المدة **4 ثوانٍ**، 30 إطاراً/ثانية، H.264، **بلا صوت**. تكتمل الحركة عند ~1.6 ث، ثم يثبت الإطار.
- المحتوى: الشعار الأبيض، جملة الدعوة، **رقم واتساب بأكبر حجم داخل كتلة خضراء** (`+90 537 790 94 54`)، الموقع `samturizmtr.com`، وحسابات إنستغرام `@samturizmtr` وتيك توك `@sam.turizm` وفيسبوك `Şam Turizm`.
- أسفل الإطار العمودي فارغ عمداً (منطقة أزرار إنستغرام وتيك توك).

## طريقة الاستخدام

اختر الملف الذي يطابق **مقاس الفيديو** و**لغة نصوصه على الشاشة**، وضعه في آخر الفيديو:

- **HyperFrames:** عنصر `<video src="…/endcard-vertical-tr.mp4" muted playsinline>` ابن مباشر للـ root، يبدأ عند نهاية آخر مشهد، ومدته 4 ث (`data-start` / `data-duration`).
- **Remotion:** `<Sequence from={…}>` يحتوي `<OffthreadVideo src={staticFile("endcard-vertical-tr.mp4")} muted />`.
- **FFmpeg:** ألصقه بعد الفيديو (concat مع إعادة ترميز بنفس المقاس و30 fps).

الصوت: يجب أن ينتهي التعليق الصوتي قبل البطاقة أو عند بدايتها، وتستمر الموسيقى تحتها وتتلاشى خلال آخر 1.5–2 ث. يجوز قصّ البطاقة إلى 3 ثوانٍ كحدّ أدنى (لا تقصّ قبل اكتمال ظهور المحتوى عند 1.6 ث).

## التعديل وإعادة التصدير

المصدر في `source/vertical/` و`source/landscape/` (HyperFrames). لا تعدّل التصميم إلا بطلب من Şam Turizm. لتغيير جملة الدعوة فقط (مثلاً لحملة) أعد التصدير بالمتغيرات:

```bash
cd brands/sam-turizm/endcard/source/vertical
npx hyperframes render --quality high --variables '{"lang":"tr","cta":"Yerinizi şimdi ayırtın","wa_label":"WhatsApp'"'"'tan yazın"}' --output ../../endcard-vertical-tr.mp4
npx hyperframes render --quality high --variables '{"lang":"ar","cta":"احجز رحلتك الآن","wa_label":"راسلنا على واتساب"}' --output ../../endcard-vertical-ar.mp4
```

إذا تغيّر رقم الهاتف أو أحد الحسابات: عدّله في الملفين `source/*/index.html`، وفي القسم 8 من `SAM_TURIZM.md`، ثم أعد تصدير الملفات الأربعة.
