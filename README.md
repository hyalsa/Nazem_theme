# Nazem Theme (ناظم)

هوية ناظم لانظمة Frappe v16: ERPNext و Frappe HR و Frappe CRM و Helpdesk.
ملكية خاصة لمؤسسة حيل. جميع الحقوق محفوظة، انظر ملف LICENSE.

## وش يسوي

- اسم النظام يصير ناظم (صفحة الدخول وعنوان المتصفح والايميلات).
- التطبيقات تاخذ اسماء عامة: ERP و HR و CRM و Framework، بدون اسم فرابي.
- يحط شعار ناظم فوق بطاقة تسجيل الدخول، وايقونات سماوية شفافة للتطبيقات.
- يعطي الواجهة تصميم ناظم: قائمة جانبية بتدرج هادي، وصفحة بيضاء بزوايا دائرية، وازرار زرقاء. نفس الشكل في Chrome وSafari والايباد.
- يعلم قائمة الترحيب في CRM وHelpdesk انها مكتملة لكل مستخدم، ويرجعها كما كانت عند الازالة.
- يخفي كل ما يوصل الى مواقع فرابي: About والدعم والمنتدى وازرار Documentation ونافذة المساعدة ورسائل الترحيب والدعاية، ويرجعها عند الازالة.
- عنوان كل ايقونة ينتهي ببصمة محتواها، فاذا تغيرت الايقونة تظهر للجميع مباشرة بدون مسح الكاش.

## الامان

- لا يوجد اي كود JavaScript من التطبيق. كل التغيير يصير في السيرفر قبل ما توصل الصفحة للمتصفح.
- لا يضيف اي رابط او دالة جديدة يقدر المتصفح يطلبها.
- اعدادات ناظم (Nazem Settings) يفتحها حساب Administrator فقط، حتى لو عند مستخدم ثاني صلاحية مدير نظام.
- هذا القفل يعتمد على بقاء server scripts معطلة في السيرفر (وهو الوضع الافتراضي). لا تفعل `server_script_enabled`.
- لا يعدل اي ملف من ملفات Frappe او ERPNext او غيرها.

## التركيب

```
cd ~/frappe-bench
bench get-app https://github.com/hyalsa/nazem_theme.git
bench --site <site> install-app nazem_theme
bench build --app nazem_theme
bench --site <site> clear-cache
bench restart
```

## التحديث

```
cd ~/frappe-bench/apps/nazem_theme && git pull
cd ~/frappe-bench
bench --site <site> migrate
bench build --app nazem_theme
bench --site <site> clear-cache
bench restart
```

## الازالة

```
bench --site <site> uninstall-app nazem_theme --yes
```

ترجع الاعدادات والاسماء الاصلية تلقائيا.

## تعديل الالوان

كل الالوان في اول ملف `nazem_theme/public/css/nazem.bundle.css`، وجنب كل لون ملاحظة توضح وش يغير.
البناء يعطي الملف اسما جديدا كل مرة، فالمتصفحات تحمل الالوان الجديدة بدون مسح الكاش.
بعد التعديل:

```
bench build --app nazem_theme
bench --site <site> clear-cache
```

## مراقبة الاخطاء

كل جزء من التطبيق ينتهي بواحدة من ثلاث حالات:

- ok: نفذ شغله.
- missed: اشتغل بدون خطا لكن ما قدر ينفذ، مثلا Frappe غير اسم اعداد.
- failed: صار خطا، فانتخطى الجزء والنظام كمل كانه التطبيق مو موجود.

حالات missed و failed تنكتب في `logs/nazem_theme.log` مع رمز مثل NZ-3fa91c، ويوصل ايميل قصير فيه اسم الموقع والرمز والوقت للعنوان المكتوب في Nazem Settings.
الرمز يرسل مرة وحدة، واذا تكرر ينحسب بس. اي رمز جديد يوصل له ايميل.
الايميلات تحتاج حساب بريد صادر مفعل في النظام.

اوامر السيرفر:

```
bench --site <site> execute nazem_theme.monitor.report        # حالة كل جزء والاخطاء والتعارضات
bench --site <site> execute nazem_theme.monitor.test_alert    # ايميل تجربة
bench --site <site> execute nazem_theme.monitor.clear_events  # مسح السجل بعد حل المشكلة
```

## الاختبار

خطة الاختبار الكاملة في ملف `TEST_PLAN.md`.
