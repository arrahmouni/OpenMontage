# Brands — الهويات البصرية للشركات

كل شركة (عميل) لها مجلد هوية مستقل هنا. **لا تخلط بين الهويات**: لا شعار ولا ألوان ولا معلومات تواصل شركة في فيديو شركة أخرى.

| المجلد | الشركة | قواعد العمل | اللقطات | الفيديوهات النهائية |
|---|---|---|---|---|
| [`sam-turizm/`](sam-turizm/README.md) | **Şam Turizm** — رحلات سياحية من تركيا إلى سوريا | [`SAM_TURIZM.md`](../SAM_TURIZM.md) | `footage/` | `output/sam-turizm/` |
| [`syria-travel/`](syria-travel/README.md) | **Syria Travel** — نقل VIP من تركيا إلى سوريا | [`clients/client-transport/CLIENT.md`](../clients/client-transport/CLIENT.md) | `footage/client-transport/` | `output/syria-travel/` |

## البنية الموحّدة لكل شركة

```
brands/<company>/
├── README.md     دليل الهوية (اقرأه قبل أي تصميم)
├── logo/         الشعارات PNG شفافة (+ source/ للملفات الأصلية)
├── fonts/        الخطوط
├── colors/       لوحة الألوان (إن وُجدت كملفات)
├── endcard/      بطاقة الختام الجاهزة (إن وُجدت)
└── source/       ملفات المصدر والتصميم
```

لإضافة شركة جديدة: أنشئ `brands/<company-slug>/` بنفس البنية، ومجلد `output/<company-slug>/` بنفس الاسم لفيديوهاتها النهائية، وضع قواعد العمل في `clients/<client>/CLIENT.md`.
