# AKP — Omar Life Tracker

متابع شخصي لليوم: الصلوات الخمس، العادات، المزاج، اليوميات، والوزن والتقدّم.
الواجهة عربية أولاً (RTL) وفيها خيار English، والتطبيق كله ملف واحد.

## الفكرة

الصفحة تفتح على تاب «النهارده»: تسجّل الصلوات (في وقتها أو متأخرة أو فايتة)، وتعلّم
العادات، وتكتب سطر «فخور بـ»، وتختار المزاج. من نفس البيانات تُحسب نتيجة اليوم وتظهر
في تاب «التقدّم»، ويجمع تاب «الأسبوع» الأرقام في مصفوفة أسبوعية.

التابات السبعة بالترتيب: النهارده، الأسبوع، اليوميات، التقويم، الأهداف، التقدّم، الإعدادات.

## index.html هو الواجهة كلها

- ملف واحد فيه HTML و CSS و JavaScript. لا npm، لا bundler، لا خطوة build.
- الخطوط (Noto Sans Arabic و Noto Kufi Arabic) مضمّنة داخل الملف بصيغة base64، فلا
  يحتاج الملف أي ملف جانبي ولا اتصالاً بالشبكة لعرضه.
- كل النصوص تمر عبر قاموس ترجمة داخل الملف (ar/en)، واختيار اللغة يُحفظ في
  `localStorage` تحت `akpLifeTrackerDataV2:languageChoice`. أول فتح يسأل: «اختار لغة التطبيق».
- الملف منشور على GitHub Pages من فرع `main`، وهذا المستودع هو مصدر الصفحة المنشورة.

## كيف ينتقل الحفظ من الشاشة إلى الشيت

1. أي تغيير في الشاشة (صلاة، عادة، مزاج، وزن، إعداد) يستدعي `persist()`.
2. `persist()` يكتب البيانات كاملة في `localStorage` تحت `akpLifeTrackerDataV2`، ويرفع
   علم `akpLifeTrackerDataV2:localChanges`، ثم يعيد الرسم فوراً. الواجهة لا تنتظر الشبكة.
3. بعد مهلة قصيرة (debounce) يرسل `saveAppData` إلى Apps Script عبر `fetch` بجسم JSON
   بالشكل `{"fn": "saveAppData", "args": [data]}`.
4. السكربت يكتب نفس الـ JSON في خلية واحدة داخل Google Sheet، ويرد بـ JSON. عند النجاح
   يُمسح علم `localChanges` ويظهر في الأعلى «All changes saved to Google Sheets».
5. لو فشل الإرسال يبقى العلم مرفوعاً، ويظهر «محفوظ على هذا الجهاز فقط»، والمحاولة
   التالية تحمل نفس البيانات.
6. عند فتح التطبيق أو عند المزامنة اليدوية: `getAppData` يجلب نسخة الشيت، وتُدمج مع
   نسخة الجهاز في `mergeData`، ثم تُحفظ محلياً. لو فيه تغييرات محلية لم تُرفع بعد،
   يسأل قبل أن يستبدلها.

نفس الرابط يخدم القراءة والكتابة، والدوال المستخدمة منه:
`getAppData`, `saveAppData`, `getJournalEntries`, `saveJournalEntry`, `getDailyWelcome`, `askGemini`.

## الباك-إند

Google Apps Script web app منشور كتطبيق ويب في حساب Google منفصل عن حساب العمل.
يخزّن بيانات التراكر كـ JSON واحد داخل خلية في Google Sheet، ويقرأ ويكتب فيها.
تسجيلات اليوميات الصوتية تُرفع إلى Google Drive وتُعاد روابطها مع الإدخال.

الرابط المستخدم حالياً، وهو نفسه المكتوب داخل `index.html`:

```
https://script.google.com/macros/s/AKfycbwKncTwu7ZDjMXHw1tqK_sywCuQ3cof3tdqwz1i-c427jckOruDNj6G1_6Ni3lXofN4/exec
```

## تطبيق الأندرويد (APK)

نفس `index.html` يُحزم داخل تطبيق أندرويد: package `com.omarsaleh.lifetracker`،
`minSdk 24`. التطبيق يعرض الملف من داخل الحزمة عبر WebView، ولهذا يظهر المضيف
`appassets.androidplatform.net` في الملف.

## تطبيق الميزانية والـ hub

- الميزانية تطبيق منفصل وله Google Sheet خاص به. ليست جزءاً من هذا المستودع.
- الصفحة الجامعة (hub) هي Google Site تجمع روابط التطبيقات.

## محتويات المستودع

| المسار | الوظيفة |
| --- | --- |
| `index.html` | التطبيق كله: الواجهة والمنطق والتخزين المحلي والمزامنة |
| `README.md` | هذا الملف: الصورة الكاملة للمشروع |
| `docs/architecture.md` | نفس الصورة بتفصيل أكبر مع مخطط نصي ومسارات البيانات |
| `sync/notion_mirror.py` | سكربت ينسخ أرقام اليوم إلى قاعدة Notion (قراءة فقط) |
| `sync/README.md` | تشغيل السكربت وإعداداته في المستودع |
| `.github/workflows/notion-sync.yml` | تشغيل المزامنة كل خمس دقائق على GitHub Actions |

## المشاكل المعروفة

1. **الـ endpoint مفتوح.** من يملك الرابط يستطيع قراءة البيانات وكتابتها. لا يوجد تحقق
   من هوية ولا مفتاح، والحماية الوحيدة أن الرابط غير مُعلن.
2. **البيانات الشخصية في حساب عمل.** الشيت والسكربت في حساب Google Workspace تابع لجهة
   العمل، لا في حساب شخصي. تغيير في سياسة الجهاز أو إغلاق الحساب يمسّ البيانات.
3. **المدرّب الذكي متوقف منذ 14 أكتوبر 2026.** تاب المدرّب و`askGemini` و`getDailyWelcome`
   تعتمد على خدمة توقفت، فالنتيجة خطأ بدل نص.
4. **الـ APK يحمل نسخة مجمّدة.** الملف يُحزم وقت البناء، فأي تعديل على الويب لا يصل إلى
   التطبيق إلا ببناء APK جديد.

## التطوير محلياً

افتح `index.html` في المتصفح مباشرة. للمزامنة مع نسخة خاصة بك، بدّل قيمة `GOOGLE_API_URL`
داخل الملف برابط نشر خاص من Apps Script يملك نفس الدوال.

## Notion mirror (read-only sync)

`notion_mirror.py` copies the tracker's daily numbers into the Notion database
"عمر — التراكر": one row per day with the date, prayers out of five, habits
completed, mood, the "proud of" line, and the day score.

It only reads. It calls the Apps Script endpoint's `getAppData` function and
never writes to the sheet, the script, or Drive.

- Endpoint: `https://script.google.com/macros/s/AKfycbwKncTwu7ZDjMXHw1tqK_sywCuQ3cof3tdqwz1i-c427jckOruDNj6G1_6Ni3lXofN4/exec`
  (the same URL is hardcoded in `index.html`)
- Notion database: https://app.notion.com/p/43a592916ea981d2a3aed473f6ff1ce1
- Arabic system notes: the Notion page "مشروع التراكر — عمر"

### Running it

```bash
python notion_mirror.py --dry-run     # print the rows it would write, touch nothing
NOTION_TOKEN=... NOTION_DATABASE_ID=... python notion_mirror.py
```

`.github/workflows/notion-sync.yml` runs it on a schedule:
`cron: "*/5 * * * *"`, every five minutes, which is GitHub's minimum interval.
Edit that line for a different interval; `workflow_dispatch` runs it by hand.

Repository settings → Secrets and variables → Actions:

- Secret `NOTION_TOKEN`: an internal Notion integration shared with the database.
- Variable `NOTION_DATABASE_ID`: the id of "عمر — التراكر".
- Optional variable `TRACKER_ENDPOINT`: overrides the endpoint in the script.

### What it guarantees

- **One row per day.** The date is the key: a new day creates a row, a day that
  already exists is updated in place, so re-running never duplicates a day and
  the mirror keeps following the tracker through the day.
- **Same numbers as the app.** The day score is the app's own formula: prayer
  rate (prayers marked on time or late × 20) and habit rate (habits done ÷
  active habits × 100), averaged and rounded. A day with only one of the two
  logged uses that one.
- **Read-only.** Nothing in this script writes to the tracker.
