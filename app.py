import os
import io
импорт html
import sqlite3
импорт секретов
from datetime import datetime
from functools import wraps
from urllib.parse import quote

из flask импортировать (
    Flask, g, request, redirect, url_for, session,
    flash, render_template_string, abort, send_file
)
from werkzeug.security import generate_password_hash, check_password_hash


BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.environ.get(
    "DATABASE_PATH",
    os.path.join(BASE_DIR, "volunteer_hub.db")
)
SITE_PHONE = "87470553007"

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

def get_db():
    если "db" не в g:
        g.db = sqlite3.connect(DB_PATH, timeout=25)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
        g.db.execute("PRAGMA busy_timeout=25000")
    return g.db


@app.teardown_appcontext
def close_db(error=None):
    db = g.pop("db", None)
    если db не равен None:
        db.close()


def columns_for(db, table):
    return {
        row["name"] for row in db.execute(f"PRAGMA table_info({table})")
    }


def add_column_if_missing(db, table, column, definition):
    если столбец отсутствует в columns_for(db, table):
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db():
    db = sqlite3.connect(DB_PATH, timeout=25)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")

    db.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        phone TEXT DEFAULT '',
        role TEXT DEFAULT 'user',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS organizations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        описание ТЕКСТ ПО УМОЛЧАНИЮ '',
        адрес ТЕКСТ ПО УМОЛЧАНИЮ '',
        phone TEXT DEFAULT '',
        volunteer_count INTEGER DEFAULT 0,
        is_active INTEGER DEFAULT 1
    );

    CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        описание ТЕКСТ ПО УМОЛЧАНИЮ '',
        place TEXT DEFAULT '',
        event_date TEXT NOT NULL,
        емкость ЦЕЛОЕ ЧИСЛО ПО УМОЛЧАНИЮ 20,
        hours_value REAL DEFAULT 2,
        создано пользователем INTEGER,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        is_active INTEGER DEFAULT 1
    );

    CREATE TABLE IF NOT EXISTS event_members (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        присутствовал INTEGER DEFAULT 0,
        UNIQUE(event_id, user_id),
        FOREIGN KEY(event_id) REFERENCES events(id) ON DELETE CASCADE,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS animal_posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        автор ТЕКСТ НЕ NULL,
        phone TEXT NOT NULL,
        post_type TEXT NOT NULL,
        title TEXT NOT NULL,
        описание ТЕКСТ НЕ NULL,
        place TEXT DEFAULT '',
        статус ТЕКСТ ПО УМОЛЧАНИЮ 'Белсенді',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS help_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        автор ТЕКСТ НЕ NULL,
        phone TEXT NOT NULL,
        title TEXT NOT NULL,
        описание ТЕКСТ НЕ NULL,
        place TEXT DEFAULT '',
        статус ТЕКСТ ПО УМОЛЧАНИЮ 'Қаралуда',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS share_posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        автор ТЕКСТ НЕ NULL,
        phone TEXT NOT NULL,
        item_name TEXT NOT NULL,
        описание ТЕКСТ НЕ NULL,
        place TEXT DEFAULT '',
        статус ТЕКСТ ПО УМОЛЧАНИЮ 'Күту',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS certificates (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cert_no TEXT NOT NULL UNIQUE,
        user_id INTEGER NOT NULL,
        event_id INTEGER NOT NULL,
        issued_at TEXT DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(user_id, event_id)
    );
    """)

    # Безопасная миграция: добавление отсутствующих столбцов без удаления существующих записей.
    для таблицы, столбца, определения в [
        ("пользователи", "телефон", "текст по умолчанию"),
        ("пользователи", "роль", "ТЕКСТ ПО УМОЛЧАНИЮ 'пользователь'),
        ("организации", "описание", "текст по умолчанию ''"),
        ("организации", "адрес", "текст по умолчанию"),
        ("организации", "телефон", "текст по умолчанию"),
        ("организации", "количество волонтеров", "целочисленное значение по умолчанию 0"),
        ("organizations", "is_active", "INTEGER DEFAULT 1"),
        ("события", "описание", "текст по умолчанию ''"),
        ("события", "место", "ТЕКСТ ПО УМОЛЧАНИЮ ''"),
        ("events", "event_date", "TEXT DEFAULT ''"),
        ("события", "емкость", "целочисленное значение по умолчанию 20"),
        ("events", "hours_value", "REAL DEFAULT 2"),
        ("events", "is_active", "INTEGER DEFAULT 1"),
        ("event_members", "attended", "INTEGER DEFAULT 0"),
        ("animal_posts", "status", "ТЕКСТ ПО УМОЛЧАНИЮ 'Белсенді'"),
        ("help_requests", "статус", "ТЕКСТ ПО УМОЛЧАНИЮ 'Қаралуда'"),
        ("share_posts", "status", "TEXT DEFAULT 'Күту'")
    ]:
        если таблица находится в {
            row["name"] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }:
            add_column_if_missing(db, table, column, definition)

    # Учетная запись администратора. Измените эти значения в настройках среды рендеринга.
    admin_email = os.environ.get("ADMIN_EMAIL", "admin@volunteer.kz").strip().lower()
    admin_password = os.environ.get("ADMIN_PASSWORD", "ChangeMe123!")
    admin = db.execute(
        "SELECT id FROM users WHERE lower(email)=?", (admin_email,)
    ).fetchone()
    Если вы не администратор:
        db.execute("""
            INSERT INTO users(name,email,password_hash,phone,role)
            ЗНАЧЕНИЯ(?,?,?,?,?)
        """, (
            "Volunteer Hub",
            admin_email,
            generate_password_hash(admin_password),
            "",
            "admin"
        ))

    # Примерные данные по организации. Количество телефонных номеров является демонстрационным.
    orgs = [
        («Волонтеры Кызылорды» қоғамдық қоры»,
         "Әлеуметтік көмек, қайырымдылық және қоғамдық жобалар.",
         «С. Төлыбеков көшесі, 2Б», «87470443001», 120),
        ("Облыстық волонтерлер фронт-офисі",
         "Волонтерлік бастамаларды үйлестіру және қолдау.",
         «Сол жағалау, 15А», «87470443002», 150),
        ("Жастар ресурстық орталығы",
         "Жастар бастамалары, білім беру және қоғамдық акциялар.",
         «Қызылорда қаласы», «87470443003», 85),
        ("Қызылорда қалалық жастар ұйымы",
         "Қалалық жастар жобалары мен эріктілік шаралары.",
         «Қызылорда қаласы», «87470443004», 70),
        ("«Бесарық» еріктілер тобы",
         "Ауыл тұрғындарына көмек және ауылды дамыту бастамалары.",
         «Бесарық ауылы», «87470443005», 45),
        ("Жануарларды қорғау еріктілері",
         "Қаңғыбас жануарларға көмек және жануарларды қорғау.",
         «Қызылорда қаласы», «87470443006», 35)
    ]

    для организации в организациях:
        db.execute("""
            ВСТАВИТЬ ИЛИ ИГНОРИРОВАТЬ В организации
            (имя, описание, адрес, телефон, количество волонтеров, активность)
            ЗНАЧЕНИЯ(?,?,?,?,?,1)
        "", org)
        # Обновить данные о демонстрации для этих предварительных записей организации.
        db.execute("""
            ОБНОВИТЬ организации
            SET description=?, address=?, phone=?, volunteer_count=?
            ГДЕ имя=?
        """, (орг[1], орг[2], орг[3], орг[4], орг[0]))

    # Примеры событий вставляются только в том случае, если заголовок еще не существует.
    sample_events = [
        («Жан-жануарларға көмек», «Жануарларға азық жеткізу және күтіміне көмектесу.»,
         «Қызылорда қаласы», «2026-12-10», 30, 3),
        («Таза Қызылорда», «Қоғамдық аумақты тазарту экологическиялық акции.»,
         «Қызылорда қаласы», «2026-12-12», 40, 3),
        ("Қарттарға қамқорлық", "Қарт адамдарға күнделікти істерде көмектесу.",
         «Қызылорда қаласы», «2026-12-15», 20, 2),
        («Мейірімділик керуені», «Киим мен китап жинау қайырымдылық акции.»,
         «Қызылорда қаласы», «2026-12-17», 35, 3),
        («Балаларға біліммен көмек», «Балаларға оқу тапсырмаларын орындауға көмектесу.»,
         «Қызылорда қаласы», «2026-12-19», 25, 2),
        («Бесарық жастары», «Ауыл аумағын абаттандыру жұмыстары.»,
         «Бесарық ауылы», «21.12.2026», 50, 4),
        («Жасыл аула», «Ағаштар мен гүлдерді күту.»,
         «Қызылорда қаласы», «2026-12-23», 25, 2),
        ("Қайырымдылық жәрмеңкесі", "Қайырымдылық жәрмеңкесін ұйымдастыру.",
         «Қызылорда қаласы», «2026-12-25», 30, 3),
        («Сырдария жағалауын тазарту», ​​«Өзен жағалауын тазарту экологиялық шарасы.»,
         «Сырдария жағалауы», «2026-12-27», 35, 3),
        ("Жақсылық эстафетасы", "Қоғамға пайдалы істерге бірге атсалысу.",
         «Қызылорда қаласы», «2026-12-29», 40, 2)
    ]

    for event in sample_events:
        exists = db.execute(
            "SELECT id FROM events WHERE title=?", (event[0],)
        ).fetchone()
        Если не существует:
            db.execute("""
                INSERT INTO events
                (title,description,place,event_date,capacity,hours_value,is_active)
                ЗНАЧЕНИЯ(?,?,?,?,?,?,1)
            "", событие)

    # Несколько примеров сообщений, добавленных один раз для новой доски.
    if db.execute("SELECT COUNT(*) FROM animal_posts").fetchone()[0] == 0:
        db.execute("""
            INSERT INTO animal_posts
            (автор, телефон, тип_публикации, заголовок, описание, место)
            ЗНАЧЕНИЯ(?,?,?,?,?,?)
        """, (
            "Волонтерский центр", SITE_PHONE, "Көмек керек",
            "Күшікке көмек қажет",
            "Күшікке уақытша күтім мен азық қажет. Алдымен телефон арқылы хабарласыңыз.",
            "Қызылорда қаласы"
        ))

    if db.execute("SELECT COUNT(*) FROM share_posts").fetchone()[0] == 0:
        db.execute("""
            INSERT INTO share_posts
            (автор, телефон, название_товаров, описание, место, статус)
            VALUES(?,?,?,?,?,'Мақұлданды')
        """, (
            "Волонтерский центр", SITE_PHONE, "Кітаптар",
            "Оқуға жарамды кітаптар. Алу шартын телефон арқылы нақтылаңыз.",
            "Қызылорда қаласы"
        ))

    db.commit()
    db.close()


# ------------------------- ПОМОЩНИКИ -------------------------

def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    return get_db().execute(
        "SELECT * FROM users WHERE id=?", (user_id,)
    ).fetchone()


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            flash("Бұл бөлімге кіру үшін алдымен жүйеге кіріңіз.")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        пользователь = текущий_пользователь()
        if not user or user["role"] != "admin":
            прерывание (403)
        return fn(*args, **kwargs)
    return wrapper


def e(value):
    return html.escape(str(value or ""), quote=True)


def page(title, content):
    return render_template_string(
        BASE,
        title=title,
        content=content,
        user=current_user(),
        site_phone=SITE_PHONE,
        messages=list(get_flashed_messages())
    )


def safe_int(value, default, minimum=1, maximum=10000):
    попробуйте:
        number = int(value)
        return max(minimum, min(number, maximum))
    except (TypeError, ValueError):
        возвращаем значение по умолчанию


def get_event_counts(db, event_id):
    return db.execute("""
        SELECT COUNT(*) AS total,
               SUM(CASE WHEN attended=1 THEN 1 ELSE 0 END) AS attended
        FROM event_members WHERE event_id=?
    "", (event_id,)).fetchone()

BASE = r"""
<!doctype html>
<html lang="kk">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }} — Центр волонтеров</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#f3f6fb;color:#172b3a;font-family:Arial,sans-serif}
header{background:#17324d;color:white;padding:15px 4%;display:flex;
align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.brand{font-size:22px;font-weight:700;color:white;text-decoration:none}
nav{display:flex;flex-wrap:wrap;gap:5px}
nav a{color:white;text-decoration:none;padding:7px 8px;font-size:14px}
main{max-width:1100px;margin:24px auto;padding:0 15px;min-height:68vh}
.hero{background:linear-gradient(120deg,#17324d,#2563eb);color:white;
padding:30px;border-radius:17px;margin-bottom:20px}
.hero h1{font-size:30px;margin-top:0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(235px,1fr));gap:15px}
.card{background:white;padding:18px;border-radius:14px;
box-shadow:0 3px 15px #0000000d;margin-bottom:15px;overflow-wrap:anywhere}
.card h3{color:#17324d;margin-top:0}
.btn,button{display:inline-block;background:#2563eb;color:white;
padding:10px 14px;border:0;border-radius:8px;text-decoration:none;cursor:pointer}
.green{background:#16845b}.red{background:#b42318}.gray{background:#475467}
input,textarea,select{width:100%;padding:11px;border:1px solid #cbd5e1;
border-radius:8px;margin:7px 0 13px;font:inherit;background:white}
textarea{min-height:90px}label{font-size:14px;font-weight:bold}
table{width:100%;border-collapse:collapse;background:white}
td,th{padding:9px;border-bottom:1px solid #e2e8f0;text-align:left;vertical-align:top}
.stat{font-size:29px;font-weight:bold;color:#2563eb}
.badge{display:inline-block;background:#e7f0ff;padding:5px 9px;border-radius:20px;font-size:12px}
.flash{padding:12px;background:#e0edff;border-radius:8px;margin:10px 0}
.muted{color:#667085;font-size:13px}
footer{text-align:center;padding:25px;color:#667085}
.progress{height:9px;background:#e5e7eb;border-radius:20px;overflow:hidden}
.progress span{display:block;height:100%;background:#2563eb}
.inline{display:inline-block;margin:3px}
hr{border:0;border-top:1px solid #e5e7eb;margin:16px 0}
#bot-toggle{position:fixed;right:17px;bottom:17px;z-index:99;border-radius:28px;background:#17324d}
#bot-panel{display:none;position:fixed;right:14px;bottom:75px;width:min(360px,calc(100% - 28px));
max-height:72vh;overflow:auto;background:white;padding:16px;border-radius:15px;
box-shadow:0 5px 25px #0004;z-index:100}
#bot-answer{display:none;background:#f3f6fb;padding:12px;border-radius:9px;margin-top:10px;line-height:1.5}
@media(max-width:600px){header{display:block}nav{margin-top:10px}
.hero h1{font-size:24px}table{font-size:12px}td,th{padding:6px}}
</style>
</head>
<body>
<заголовок>
<a class="brand" href="/">Центр волонтеров</a>
<nav>
<a href="/">Басты бет</a><a href="/organizations">Ұйымдар</a>
<a href="/events">Іс-шаралар</a><a href="/animals">Жануарларға көмек</a>
<a href="/help">Көмек сұрау</a><a href="/share">Заттармен бөлісу</a>
<a href="/stats">Статистика</a>
{% если пользователь %}
<a href="/profile">Профиль</a>
{% if user['role']=='admin' %}<a href="/admin">Әкімші</a>{% endif %}
<a href="/logout">Шығу</a>
{% else %}
<a href="/login">Кіру</a><a href="/register">Тіркелу</a>
{% endif %}
</nav>
</header>
<main>
{% for message in messages %}<div class="flash">{{ message }}</div>{% endfor %}
{{ content|safe }}
</main>
<футер>
Центр волонтеров · Қызылорда волонтерлеры порталы
<p>Байланыс: <a href="tel:+77470553007">+7 747 055 30 07</a></p>
<p class="muted">Ұйымдарға арналған кейбір телефондар мужчины волонтеры саны — демонстрационалық деректер.</p>
</footer>

<button id="bot-toggle" type="button">💬 Көмекші</button>
<div id="bot-panel">
<button class="gray" type="button" onclick="document.getElementById('bot-panel').style.display='none'">Жабу</button>
<h3>Көмекші бот</h3>
<p class="muted">Төменнен сұрақ таңдаңыз.</p>
<select id="bot-select"><option value="">Сұрақты таңдаңыз</option></select>
<div id="bot-answer"></div>
</div>
<script>
const qa = [
["Волонтерский центр не деген?","Бұл Қызылорда волонтерлеріне арналған портал."],
["Қалай волонтер боламын?", "Тіркелу бөлиминен аккаунт ашып, іс-шараларға қатыса аласыз."],
["Қалай тіркелемін?", "Тіркелу батырмасын басып, аты-жөніңізді, эл. және құпиясөзді ангізіңіз."],
["Жүйеге қалай кіремін?", "Киру болімінде напишите мен құпиясөзді ангізіңіз."],
["Құпиясөзді ұмытсам ше?","Құпиясөзді қалпына келтіру Функции әзірге жоқ. Әкімшіге хабарласыңыз."],
["Іс-шараларды қайдан көремін?", "Іс-шаралар бөліміне өтіңіз."],
["Іс-шараға қалай қатысамын?", "Жүйеге кіріп, қалаған іс-шарадағы Қатысу батырман басыңыз."],
["Орын қалмаса ше?", "Орын саны толған кезде тіркелу жабылады. Басқа іс-шараны таңдаңыз."],
["Екі рет тіркеле аламын ба?", "Жоқ, бір аккаунт бір іс-шараға бір рет қана тиркеле алады."],
["Іс-шараны кім қоса алады?", "Әкімші панелинен жаңа іс-шара қосылады."],
["Қатысуды кім растайды?", "Іс-шараға нақты қатысқаныңызды әкімші растайды."],
["Сертификатты қалай аламын?","Қатысуыңыз расталғаннан кейін профильден PDF сертификат жүктейсіз."],
["Сертификат қайда орналасқан?", "Профильдегі қатысқан ис-шаралар тізимінде."],
["Сертификаты қалай тексеремин?", "Сертификаты QR-коды немесе тексеру сілтемесін ашыңыз."],
["Сағат қалай есептеледі?", "Қатысу расталғаннан кейін іс-шараның сағат саны есептеледі."],
["Ұйымдар тізіми қайда?", "Ұйымдар бөлимінде."],
["Ұйымға қалай хабарласамын?", "Ұйым карточкасындағы телефон нөмірине хабарласыңыз. Кейбір нөмірлер үлгі ретінде берілген."],
["Жануарларға көмек қалай беріледі?", "Жануарларға көмек бөлімінде хабарландыру жариялаңыз."],
["Жануар туралы хабарландыру қалай қосамын?", "Форманы толтырып, жариялау батырмасын басыңыз."],
["Жоғалған жануар туралы жаза аламын ба?", "Иә, хабарландыру түренен Жоғалған жануар дегенді таңдаңыз."],
["Табылған жануар туралы жаза аламын ба?", "Иә, хабарландыру түрен Табылған жануар дегенді таңдаңыз."],
["Көмек сұрауын қалай жіберемін?", "Көмек сұрау бөліміне кіріп, формы толтырыңыз."],
["Көмек сұрауын кім көреді?", "Жариаланған сұрауды сайт қолданушылары көре лады."],
["Қандай заттар беруге болады?", "Кийм, кітап, аяқкиім және қолдануға жарамды басқа заттар."],
["Затты қалай ұсынамын?", "Заттармен бөлісу бөліміндегі формны толтырыңыз."],
["Затым неге көрінбейді?", "Жариаланым әкімші мақұлдаханнан кейін көрсетіледі."],
["Статистика қайдан көремін?", "Статистика бөлимінен."],
["Профиль не кэрсетіледі?", "Аты-жөніңіз, электронная почта, қатысқан іс-шаралар және волонтерлик сағаттар."],
["Әкімші панеліне кім кіреди?", "Тек әкімші рөли бар аккаунт."],
["Құпиясөзді ешкімге бермеңіз. Бейтаныс адамдармен кездескенде қауіпсіз қоғамдық орынды таңдаңыз."]
];
const select = document.getElementById("bot-select");
qa.forEach((item,i)=>{let o=document.createElement("option");o.value=i;o.textContent=item[0];select.appendChild(o)});
select.addEventListener("change",()=>{
 const box=document.getElementById("bot-answer");
 if(select.value===""){box.style.display="none";return;}
 box.textContent=qa[Number(select.value)][1];box.style.display="block";
});
document.getElementById("bot-toggle").addEventListener("click",()=>{
 const p=document.getElementById("bot-panel");
 p.style.display=p.style.display==="block"?"none":"block";
});
</script>
</body>
</html>
"""

@app.route("/")
def index():
    db = get_db()
    users = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    orgs = db.execute(
        "SELECT COUNT(*) FROM organizations WHERE is_active=1"
    ).fetchone()[0]
    events = db.execute(
        "SELECT COUNT(*) FROM events WHERE is_active=1"
    ).fetchone()[0]
    joined = db.execute("SELECT COUNT(*) FROM event_members").fetchone()[0]

    content = f"""
    <section class="hero">
      <h1>Жақсылық жасауды бүгіннен баста!</h1>
      <p>Қызылорда волонтеров, ұйымдарынок және и гі бастамаларды біріктиретітін на порталах Volunteer Hub.</p>
      <a class="btn green" href="/events">Іс-шараларды көру</a>
      <a class="btn" href="/register">Волонтер болу</a>
    </section>
    <div class="grid">
      <div class="card"><div class="stat">{users</div><p>Тіркелген қолданушы</p></div>
      <div class="card"><div class="stat">{orgs}</div><p>Ұйым</p></div>
      <div class="card"><div class="stat">{events</div><p>Белсенді іс-шара</p></div>
      <div class="card"><div class="stat">{присоединился</div><p>Тіркелу саны</p></div>
    </div>
    <div class="card">
      <h2>Портал мүмкіндіктері</h2>
      <div class="grid">
        <p>🤝 Волонтерлик іс-шараларға қатысу</p>
        <p>🏢 Ұйымдар туралы ақпарат</p>
        <p>🐾 Жануарларға көмек</p>
        <p>🎁 Заттармен бөлісу</p>
        <p>📄 PDF-сертификат алу</p>
        <p>📊 Волонтерлік статистика</p>
      </div>
    </div>
    """
    вернуться на страницу("Басты бет",content)
    

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        телефон = request.form.get("телефон", "").strip()
        password = request.form.get("password", "")

        если не имя, не адрес электронной почты или длина (пароль) < 6:
            flash("Барлық міндетті өрісті толтырыңыз. Құпиясөз кемінде 6 таңба болуы керек.")
        иначе:
            db = get_db()
            попробуйте:
                db.execute("""
                    INSERT INTO users(name,email,password_hash,phone,role)
                    VALUES(?,?,?,?, 'user')
                """, (имя, email, generate_password_hash(password), телефон))
                db.commit()
                flash("Тіркелу сәтті аяқталды. Енді жүйеге кіріңіз.")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("Бұл email бұрын тіркелген.")

    content = """
    <div class="card">
      <h2>Тіркелу</h2>
      <form method="post">
        <label>Аты-жөніңіз</label><input name="name" требуется maxlength="100">
        <label>Электронная почта</label><input name="email" type="email" required>
        <label>Телефон</label><input name="phone" maxlength="30">
        <label>Құпиясөз (кемінде 6 таңба)</label><input name="password" type="password" minlength="6" требуется>
        <button>Тіркелу</button>
      </form>
    </div>
    """
    return page("Тіркелу", content)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute(
            "SELECT * FROM users WHERE lower(email)=?", (email,)
        ).fetchone()

        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            flash("Жүйеге сәтті кірдіңіз.")
            return redirect(url_for("index"))
        flash("Электронное письмо немесе құпиясөз қате.")

    content = """
    <div class="card">
      <h2>Жүйеге кіру</h2>
      <form method="post">
        <label>Электронная почта</label><input name="email" type="email" required>
        <label>Құпиясөз</label><input name="password" type="password" required>
        <button>Кіру</button>
      </form>
      <p>Аккаунтыңыз жоқ па? <a href="/register">Тіркелу</a></p>
    </div>
    """
    return page("Кіру", content)


@app.route("/logout")
def logout():
    session.clear()
    flash("Жүйеден шықтыңыз.")
    return redirect(url_for("index"))

@app.route("/organizations")
def organizations():
    db = get_db()
    rows = db.execute("""
        ВЫБРАТЬ * ИЗ организаций
        ГДЕ is_active=1 ORDER BY id
    """).fetchall()

    cards = ""
    для организации в строках:
        phone = e(org["phone"])
        cards += f"""
        <div class="card">
          <h3>{e(org['name'])}</h3>
          <p>{e(org['description'])}</p>
          <p>📍 <b>Мекенжай:</b> {e(org['address'])}</p>
          <p>👥 <b>Волонтер саны:</b> шамамен {e(org['volunteer_count'])</p>
          <p>📞 <b>Телефон:</b> {phone}</p>
          <p class="muted">Телефон немирі мен адам саны демонстрационныелық дерек болуы мүмкін.</p>
          <a class="btn" href="tel:{phone}">Қоңырау шалу</a>
        </div>
        """

    content = "<h1>Волонтерлик ұйымдар</h1><div class='grid'>" + карточки + "</div>"
    return page("Ұйымдар", content)



@app.route("/events", methods=["GET", "POST"])
def events():
    db = get_db()

    if request.method == "POST":
        пользователь = текущий_пользователь()
        if not user or user["role"] != "admin":
            прерывание (403)

        title = request.form.get("title", "").strip()
        описание = request.form.get("описание", "").strip()
        place = request.form.get("place", "").strip()
        event_date = request.form.get("event_date", "").strip()
        capacity = safe_int(request.form.get("capacity"), 20, 1, 10000)
        часы = safe_int(request.form.get("hours_value"), 2, 1, 100)

        если заголовок и дата события:
            db.execute("""
                INSERT INTO events
                (title,description,place,event_date,capacity,hours_value,created_by,is_active)
                ЗНАЧЕНИЯ(?,?,?,?,?,?,?,1)
            """, (title, description, place, event_date, capacity, hours, user["id"]))
            db.commit()
            flash("Іс-шара қопросды.")
            return redirect(url_for("events"))
        flash("Іс-шара атауы мен күні миндетті.")

    rows = db.execute("""
        SELECT e.*,
        (SELECT COUNT(*) FROM event_members m WHERE m.event_id=e.id) AS joined
        FROM events e WHERE e.is_active=1
        ORDER BY e.event_date,e.id
    """).fetchall()

    cards = ""
    для события в строках:
        joined = event["joined"] or 0
        полный = присоединенный >= (событие["емкость"] или 0)
        status = "Орын жоқ" if full else f"Бос орын: {event['capacity']-joined}"
        действие = ""
        пользователь = текущий_пользователь()
        если пользователь не заполнен полностью:
            already = db.execute(
                "SELECT id FROM event_members WHERE event_id=? AND user_id=?",
                (event["id"], user["id"])
            ).fetchone()
            Если уже:
                action = "<span class='badge'>С зіркелгенсіз</span>"
            иначе:
                действие = f"""
                <form method="post" action="/event/{event['id']}/join">
                  <button class="green">Қатысу</button>
                </form>"""
        elif not user:
            action = "<a class='btn' href='/login'>Қатысу үшін кіру</a>"

        cards += f"""
        <div class="card">
          <h3>{e(event['title'])}</h3>
          <p>{e(event['description'])}</p>
          <p>📍 {e(event['place'])}</p>
          <p>📅 {e(event['event_date'])}</p>
          <p>⏱ {e(event['hours_value'])} сағат</p>
          <p>👥 {joined}/{event['capacity']} қатысушы</p>
          <span class="badge">{status}</span><br><br>
          {action}
        </div>
        """

    content = "<h1>Волонтерлик іс-шаралар</h1><div class='grid'>" + карточки + "</div>"
    если не строк:
        content += "<div class='card'>Әзірге іс-шара жоқ.</div>"
    return page("Іс-шаралар", content)


@app.route("/event/<int:event_id>/join", methods=["POST"])
@login_required
def join_event(event_id):
    db = get_db()
    пользователь = текущий_пользователь()


        db.execute("BEGIN IMMEDIATE")
        событие = db.execute("""
            SELECT * FROM events WHERE id=? AND is_active=1
        "", (event_id,)).fetchone()

        Если событие не установлено:
            db.rollback()
            прерывание (404)

        existing = db.execute("""
            SELECT id FROM event_members WHERE event_id=? AND user_id=?
        """, (event_id, user["id"])).fetchone()

        если существует:
            db.rollback()
            flash("Сіз бұл іс-шараға бұрын тіркелгенсіз.")
            return redirect(url_for("events"))

        count = db.execute("""
            SELECT COUNT(*) FROM event_members WHERE event_id=?
        """, (event_id,)).fetchone()[0]

        если count >= event["capacity"]:
            db.rollback()
            flash("Кешіріңіз, бос орын қалмады.")
            return redirect(url_for("events"))

        db.execute("""
            INSERT INTO event_members(event_id,user_id,attended)
            ЗНАЧЕНИЯ(?,?,0)
        """, (event_id, user["id"]))
        db.commit()
        flash("Іс-шараға сәтті тіркелдіңіз.")
    except sqlite3.IntegrityError:
        db.rollback()
        flash("Сіз бұл іс-шараға бұрын тіркелгенсіз.")

    return redirect(url_for("events"))


@app.route("/animals", methods=["GET", "POST"])
def animals():
    db = get_db()
    if request.method == "POST":
        автор = request.form.get("автор", "").strip()
        телефон = request.form.get("телефон", "").strip()
        post_type = request.form.get("post_type", "").strip()
        title = request.form.get("title", "").strip()
        описание = request.form.get("описание", "").strip()
        place_name = request.form.get("place", "").strip()

        если все ([автор, телефон, тип публикации, заголовок, описание]):
            db.execute("""
                INSERT INTO animal_posts
                (автор, телефон, тип_публикации, заголовок, описание, место)
                ЗНАЧЕНИЯ(?,?,?,?,?,?)
            """, (автор, телефон, тип_почты, заголовок, описание, название_места))
            db.commit()
            flash("Хабарландыру жарияланды.")
            return redirect(url_for("animals"))
        flash("Барлық міндетті өрісті толтырыңыз.")

    rows = db.execute("""
        SELECT * FROM animal_posts ORDER BY id DESC
    """).fetchall()

    cards = ""
    для строки в строках:
        cards += f"""
        <div class="card">
          <span class="badge">{e(row['post_type'])}</span>
          <h3>{e(row['title'])}</h3>
          <p>{e(row['description'])}</p>
          <p>📍 {e(row['place'])}</p>
          <p>Автор: {e(row['author'])}</p>
          <p>📞 {e(row['phone'])}</p>
          <a class="btn" href="tel:{e(row['phone'])}">Хабарласу</a>
        </div>
        """

    форма = """
    <div class="card">
      <h2>Хабарландыру қосу</h2>
      <form method="post">
        <label>Аты-жөніңіз</label><input name="author" required>
        <label>Телефон</label><input name="phone" required>
        <label>Хабарландыру түрі</label>
        <select name="post_type" required>
          <option>Көмек керек</option><option>Жоғалған жануар</option>
          <option>Табылған жануар</option><option>Көмек ұсынамын</option>
        </select>
        <label>Тақырып</label><input name="title" required>
        <label>Сипаттама</label><textarea name="description" required></textarea>
        <label>Мекенжай</label><input name="place">
        <button>Жариалау</button>
      </form>
    </div>
    """
    return page("Жануарларға көмек", "<h1>Жануарларға көмек</h1>" + форма + "<div class='grid'>" + карточки + "</div>")



@app.route("/help", methods=["GET", "POST"])
def help_posts():
    db = get_db()
    if request.method == "POST":
        автор = request.form.get("автор", "").strip()
        телефон = request.form.get("телефон", "").strip()
        title = request.form.get("title", "").strip()
        описание = request.form.get("описание", "").strip()
        place_name = request.form.get("place", "").strip()
        пользователь = текущий_пользователь()

        если все ([автор, телефон, название, описание]):
            db.execute("""
                INSERT INTO help_requests
                (user_id,author,phone,title,description,place)
                ЗНАЧЕНИЯ(?,?,?,?,?,?)
            """, (user["id"] if user else None, author, phone, title, description, place_name))
            db.commit()
            flash("Көмек сұрауы жарияланды.")
            return redirect(url_for("help_posts"))
        flash("Міндетті өрістерді толтырыңыз."

    rows = db.execute("""
        SELECT * FROM help_requests ORDER BY id DESC
    """).fetchall()

    cards = ""
    для строки в строках:
        cards += f"""
        <div class="card">
          <h3>{e(row['title'])}</h3>
          <p>{e(row['description'])}</p>
          <p>📍 {e(row['place'])}</p>
          <p>Автор: {e(row['author'])} · {e(row['phone'])}</p>
          <span class="badge">{e(row['status'])}</span>
        </div>
        """

    форма = """
    <div class="card">
      <h2>Көмек сұрау</h2>
      <form method="post">
        <label>Аты-жөніңіз</label><input name="author" required>
        <label>Телефон</label><input name="phone" required>
        <label>Тақырып</label><input name="title" required>
        <label>Не қажет?</label><textarea name="description" required></textarea>
        <label>Мекенжай</label><input name="place">
        <button>Жіберу</button>
      </form>
    </div>
    """
    return page("Көмек сұрау", "<h1>Көмек сұраулары</h1>" + форма + "<div class='grid'>" + карточки + "</div>")

@app.route("/share", methods=["GET", "POST"])
def share_posts():
    db = get_db()
    if request.method == "POST":
        автор = request.form.get("автор", "").strip()
        телефон = request.form.get("телефон", "").strip()
        item_name = request.form.get("item_name", "").strip()
        описание = request.form.get("описание", "").strip()
        place_name = request.form.get("place", "").strip()
        пользователь = текущий_пользователь()

        если все ([автор, телефон, название товара, описание]):
            db.execute("""
                INSERT INTO share_posts
                (user_id,author,phone,item_name,description,place,status)
                VALUES(?,?,?,?,?,?,'Күту')
            """, (user["id"] if user else None, author, phone, item_name, description, place_name))
            db.commit()
            flash("Ұсынысыңыз әкімшіге жіберілді."
            return redirect(url_for("share_posts"))
        flash("Міндетті өрістерді толтырыңыз."

    rows = db.execute("""
        SELECT * FROM share_posts
        Статус ГДЕ В («Мақұлданды», «Одобрено»)
        Сортировать по идентификатору Описание
    """).fetchall()

    cards = ""
    для строки в строках:
        cards += f"""
        <div class="card">
          <h3>{e(row['item_name'])}</h3>
          <p>{e(row['description'])}</p>
          <p>📍 {e(row['place'])}</p>
          <p>Ұсынған: {e(row['author'])}</p>
          <p>📞 {e(row['phone'])}</p>
          <a class="btn" href="tel:{e(row['phone'])}">Хабарласу</a>
        </div>
        """

    форма = """
    <div class="card">
      <h2>Зат ұсыну</h2>
      <form method="post">
        <label>Аты-жөніңіз</label><input name="author" required>
        <label>Телефон</label><input name="phone" required>
        <label>Зат атауы</label><input name="item_name" обязателен>
        <label>Сипаттама</label><textarea name="description" required></textarea>
        <label>Мекенжай</label><input name="place">
        <button>Әкімшіге жіберу</button>
      </form>
    </div>
    """
    return page("Заттармен бөлісу", "<h1>Заттармен бөлісу</h1>" + форма + "<div class='grid'>" + карточки + "</div>"
@app.route("/profile")
@login_required
def profile():
    пользователь = текущий_пользователь()
    db = get_db()

    rows = db.execute("""
        SELECT e.*,m.attended,c.cert_no
        FROM event_members m
        JIN events e ON e.id=m.event_id
        Сертификаты LEFT JOIN c
          ON c.event_id=e.id AND c.user_id=m.user_id
        ГДЕ m.user_id=?
        ORDER BY e.event_date DESC
    "", (user["id"],)).fetchall()

    total_hours = db.execute("""
        SELECT COALESCE(SUM(e.hours_value),0)
        FROM event_members m JOIN events e ON e.id=m.event_id
        ГДЕ m.user_id=? И m.attended=1
    """, (user["id"],)).fetchone()[0]

    таблица = ""
    для строки в строках:
        сертификат = ""
        если строка["посетил"]:
            сертификат = f"<a class='btn green' href='/certificate/{row['id']}.pdf'>PDF сертификат</a>"
        table += f"""
        <tr>
          <td>{e(row['title'])}</td><td>{e(row['event_date'])}</td>
          <td>{'Расталды' if row['attended'] else 'Күтілуде'</td>
          <td>{certificate}</td>
        </tr>
        """

    content = f"""
    <div class="card">
      <h1>Менің профильім</h1>
      <p><b>Аты-жөні:</b> {e(user['name'])}</p>
      <p><b>Электронная почта:</b> {e(user['email'])}</p>
      <p><b>Телефон:</b> {e(user['phone'])}</p>
      <p><b>Рөлі:</b> {e(user['role'])}</p>
      <p><b>Волонтерлик:</b> <span class="stat">{total_hours</span></p>
    </div>
    <div class="card">
      <h2>Мен қатысатин іс-шаралар</h2>
      <table><tr><th>Іс-шара</th><th>Күні</th><th>Қатысу</th><th>Сертификат</th></tr>
      {table or '<tr><td colspan="4">Әзірге іс-шараға тіркелмегенсіз.</td></tr>'}
      </table>
    </div>
    """
    return page("Профиль", content)
    
@app.route("/certificate/<int:event_id>.pdf")
@login_required
def certificate(event_id):
    пользователь = текущий_пользователь()
    db = get_db()

    record = db.execute("""
        SELECT e.*,m.attended
        ОТ событий e
        JOIN event_members m ON m.event_id=e.id
        ГДЕ e.id=? И m.user_id=?
    """, (event_id, user["id"])).fetchone()

    если запись не сделана или не записано ["присутствовал"]:
        прерывание (403)

    cert = db.execute("""
        SELECT * FROM certificates WHERE user_id=? AND event_id=?
    "", (user["id"], event_id)).fetchone()

    если не сертификат:
        cert_no = secrets.token_hex(5).upper()
        db.execute("""
            INSERT OR IGNORE INTO certificates(cert_no,user_id,event_id)
            ЗНАЧЕНИЯ(?,?,?)
        """, (cert_no, user["id"], event_id))
        db.commit()
        cert = db.execute("""
            SELECT * FROM certificates WHERE user_id=? AND event_id=?
        "", (user["id"], event_id)).fetchone()

    попробуйте:
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.pdfgen import canvas
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.lib import colors
        from reportlab.lib.utils import ImageReader
    except ImportError:
        return "PDF жасау үшін требования.txt ішіне reportlab орнатыңыз.", 500

    output = io.BytesIO()
    pdf = canvas.Canvas(output, pagesize=landscape(A4))
    ширина, высота = альбомная ориентация (A4)

    # Попробуйте использовать шрифт Unicode для казахских букв.
    font_name = "Helvetica"
    font_paths = [
        os.path.join(BASE_DIR, "DejaVuSans.ttf"),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    ]
    for font_path in font_paths:
        если os.path.exists(font_path):
            попробуйте:
                pdfmetrics.registerFont(TTFont("DejaVu", font_path))
                font_name = "DejaVu"
                перерыв
            кроме исключения:
                пароль

    pdf.setStrokeColor(colors.HexColor("#2563eb"))
    pdf.setLineWidth(5)
    pdf.rect(25, 25, width - 50, height - 50)
    pdf.setFillColor(colors.HexColor("#17324d"))
    pdf.setFont(font_name, 27)
    pdf.drawCentredString(ширина / 2, высота - 105, "СЕРТИФИКАТ")
    pdf.setFont(font_name, 15)
    pdf.setFillColor(colors.black)
    pdf.drawCentredString(ширина / 2, высота - 155, "Осы сертификат")
    pdf.setFont(font_name, 23)
    pdf.drawCentredString(width / 2, height - 195, user["name"])
    pdf.setFont(font_name, 14)
    pdf.drawCentredString(ширина / 2, высота - 235, "эріктілік іс-шарасына қатысқанын растайды:")
    pdf.setFont(font_name, 18)
    pdf.drawCentredString(width / 2, height - 270, record["title"])
    pdf.setFont(font_name, 12)
    pdf.drawCentredString(
        ширина / 2, высота - 305,
        f"Іс-шара күні: {record['event_date']} · Сағат: {record['hours_value']}"
    )
    pdf.drawCentredString(width / 2, 75, f"Сертификат № {cert['cert_no']}")

    # Добавить QR-код, если установлен пакет qrcode.
    попробуйте:
        импорт qrcode
        verify_url = request.url_root.rstrip("/") + url_for(
            "verify_certificate", cert_no=cert["cert_no"]
        )
        qr = qrcode.make(verify_url)
        qr_buffer = io.BytesIO()
        qr.save(qr_buffer, format="PNG")
        qr_buffer.seek(0)
        pdf.drawImage(ImageReader(qr_buffer), width - 145, 55, 75, 75)
    кроме исключения:
        пароль

    pdf.save()
    output.seek(0)

    filename = f"certificate_{cert['cert_no']}.pdf"
    return send_file(
        output, mimetype="application/pdf",
        as_attachment=True, download_name=filename
    )


@app.route("/verify/<cert_no>")
def verify_certificate(cert_no):
    row = get_db().execute("""
        SELECT c.cert_no,c.issued_at,u.name,e.title,e.event_date
        ОТ сертификатов c
        Присоединиться к пользователям u на u.id=c.user_id
        JOIN events e ON e.id=c.event_id
        ГДЕ c.cert_no=?
    """, (cert_no.upper(),)).fetchone()

    если не строка:
        return page("Тексеру", "<div class='card'><h2>Сертификат табылмады</h2></div>"), 404

    content = f"""
    <div class="card">
      <h1>Сертификат расталды</h1>
      <p><b>Сертификат №:</b> {e(row['cert_no'])}</p>
      <p><b>Қатысуши:</b> {e(row['name'])}</p>
      <p><b>Іс-шара:</b> {e(row['title'])}</p>
      <p><b>Күні:</b> {e(row['event_date'])}</p>
      <span class="badge">Сертификат Жарамды</span>
    </div>
    """
    вернуться на страницу("Сертификат тексеру",content)

@app.route("/stats")
def stats():
    db = get_db()
    users = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    orgs = db.execute(
        "SELECT COUNT(*) FROM organizations WHERE is_active=1"
    ).fetchone()[0]
    events = db.execute(
        "SELECT COUNT(*) FROM events WHERE is_active=1"
    ).fetchone()[0]
    members = db.execute("SELECT COUNT(*) FROM event_members").fetchone()[0]
    attended = db.execute(
        "SELECT COUNT(*) FROM event_members WHERE attended=1"
    ).fetchone()[0]
    hours = db.execute("""
        SELECT COALESCE(SUM(e.hours_value),0)
        FROM event_members m JOIN events e ON e.id=m.event_id
        ГДЕ m.attended=1
    """).fetchone()[0]

    content = f"""
    <h1>Портал статистики</h1>
    <div class="grid">
      <div class="card"><div class="stat">{users}</div>Қолданушы</div>
      <div class="card"><div class="stat">{orgs}</div>Ұйым</div>
      <div class="card"><div class="stat">{events</div>Белсенді іс-шара</div>
      <div class="card"><div class="stat">{members}</div>Тіркелу</div>
      <div class="card"><div class="stat">{attended</div>Расталған қатысу</div>
      <div class="card"><div class="stat">{hours</div>Волонтерлик сағат</div>
    </div>
    <div class="card">
      <h2>Қатысу көрсеткіші</h2>
      <div class="progress"><span style="width:{min(100, int(attended / max(1,members) * 100))}%"></span></div>
      <p>{присутствовало} / {участники} тіркелудің қатысуы расталған.</p>
    </div>
    """
    return page("Статистика", content)



@app.route("/admin", methods=["GET", "POST"])
@admin_required
def admin():
    db = get_db()

    if request.method == "POST":
        действие = request.form.get("действие", "")

        если action == "add_event":
            title = request.form.get("title", "").strip()
            описание = request.form.get("описание", "").strip()
            place_name = request.form.get("place", "").strip()
            event_date = request.form.get("event_date", "").strip()
            capacity = safe_int(request.form.get("capacity"), 20, 1, 10000)
            часы = safe_int(request.form.get("hours_value"), 2, 1, 100)

            если заголовок и дата события:
                db.execute("""
                    INSERT INTO events
                    (title,description,place,event_date,capacity,hours_value,is_active)
                    ЗНАЧЕНИЯ(?,?,?,?,?,?,1)
                """, (title, description, place_name, event_date, capacity, hours))
                db.commit()
                flash("Іс-шара қопросды.")
            иначе:
                flash("Іс-шара атауы мен күні миндетті.")

        elif action == "add_org":
            name = request.form.get("name", "").strip()
            описание = request.form.get("описание", "").strip()
            адрес = request.form.get("адрес", "").strip()
            телефон = request.form.get("телефон", "").strip()
            count = safe_int(request.form.get("volunteer_count"), 0, 0, 100000)

            если имя:
                попробуйте:
                    db.execute("""
                        ВСТАВИТЬ В организации
                        (имя, описание, адрес, телефон, количество волонтеров, активность)
                        ЗНАЧЕНИЯ(?,?,?,?,?,1)
                    """, (имя, описание, адрес, телефон, количество))
                    db.commit()
                    flash("Ұйым қосылды.")
                except sqlite3.IntegrityError:
                    flash("Бұл ұйым бұрыннан бар.")
            иначе:
                flash("Ұйым атауын engізіңіз.")

        return redirect(url_for("admin"))

    events_rows = db.execute("""
        SELECT e.*,
        (SELECT COUNT(*) FROM event_members m WHERE m.event_id=e.id) AS joined
        FROM events e ORDER BY e.event_date DESC
    """).fetchall()

    event_rows_html = ""
    for ev in events_rows:
        members = db.execute("""
            SELECT u.id,u.name,u.email,m.attended
            FROM event_members m JOIN users u ON u.id=m.user_id
            ГДЕ m.event_id=? ОРДЕРОВАТЬ ПО u.name
        """, (ev["id"],)).fetchall()

        member_html = ""
        для участников в составе участников:
            button_label = "Қатысты деп белгілеу" если не участник["присутствовал"] else "Қатысуды алып тастау"
            next_value = 1, если не member["attended"], иначе 0
            member_html += f"""
            <div class="card">
              {e(member['name'])} ({e(member['email'])})
              <span class="badge">{'Қатысты' ifmember['attended'] else 'Күтілуде'</span>
              <form class="inline" method="post" action="/admin/attendance/{ev['id']}/{member['id']}">
                <input type="hidden" name="attended" value="{next_value}">
                <button class="green">{button_label}</button>
              </form>
            </div>
            """

        event_rows_html += f"""
        <div class="card">
          <h3>{e(ev['title'])}</h3>
          <p>{e(ev['event_date'])} · {ev['joined']}/{ev['capacity']} адам</p>
          <p>{e(ev['place'])}</p>
          <form class="inline" method="post" action="/admin/event/{ev['id']}/toggle">
            <input type="hidden" name="active" value="{0 if ev['is_active'] else 1}">
            <button class="gray">{'Жасыру' if ev['is_active'] else 'Қайта қосу'</button>
          </form>
          <form class="inline" method="post" action="/admin/event/{ev['id']}/edit">
            <input name="capacity" type="number" min="1" value="{ev['capacity']}" required>
            <input name="hours_value" type="number" min="1" value="{ev['hours_value']}" required>
            <button>Сақтау</button>
          </form>
          <h4>Қатысушылар</h4>
          {member_html или '<p class="muted">Тіркелген адам жоқ.</p>'}
        </div>
        """

    org_rows = db.execute(
        "SELECT * FROM organizations ORDER BY name"
    ).fetchall()
    org_html = ""
    for org in org_rows:
        org_html += f"""
        <div class="card">
          <h3>{e(org['name'])}</h3>
          <form method="post" action="/admin/org/{org['id']}/edit">
            <label>Сипаттама</label><input name="description" value="{e(org['description'])}">
            <label>Мекенжай</label><input name="address" value="{e(org['address'])}">
            <label>Телефон</label><input name="phone" value="{e(org['phone'])}">
            <label>Волонтер саны (шамамен)</label><input type="number" name="volunteer_count" min="0" value="{org['volunteer_count']}">
            <button>Өзгерісті сақтау</button>
          </form>
          <form method="post" action="/admin/org/{org['id']}/toggle">
            <input type="hidden" name="active" value="{0 if org['is_active'] else 1}">
            <button class="gray">{'Жасыру' if org['is_active'] else 'Қайта қосу'}</button>
          </form>
        </div>
        """

    share_rows = db.execute("""
        SELECT * FROM share_posts WHERE status='Күту' ORDER BY id DESC
    """).fetchall()
    share_html = ""
    for post in share_rows:
        share_html += f"""
        <div class="card">
          <h3>{e(post['item_name'])}</h3>
          <p>{e(post['description'])}</p>
          <p>{e(post['author'])} · {e(post['phone'])}</p>
          <form method="post" action="/admin/share/{post['id']}/approve">
            <button class="green">Мақұлдау</button>
          </form>
        </div>
        """

    content = f"""
    <h1>Әкімші панелі</h1>
    <div class="grid">
      <div class="card">
        <h2>Іс-шара қосу</h2>
        <form method="post">
          <input type="hidden" name="action" value="add_event">
          <label>Атауы</label><input name="title" required>
          <label>Сипаттамасы</label><textarea name="description"></textarea>
          <label>Өтетін орны</label><input name="place">
          <label>Күні</label><input type="date" name="event_date" required>
          <label>Орын саны</label><input type="number" name="capacity" value="20" min="1">
          <label>Сағат</label><input type="number" name="hours_value" value="2" min="1">
          <button>Іс-шара қосу</button>
        </form>
      </div>
      <div class="card">
        <h2>Ұйым қосу</h2>
        <form method="post">
          <input type="hidden" name="action" value="add_org">
          <label>Ұйым атауы</label><input name="name" required>
          <label>Сипаттама</label><textarea name="description"></textarea>
          <label>Мекенжай</label><input name="address">
          <label>Телефон</label><input name="phone">
          <label>Волонтер саны</label><input type="number" name="volunteer_count" value="0" min="0">
          <button>Ұйым қосу</button>
        </form>
      </div>
    </div>
    <h2>Іс-шараларды басқару және қатысуды растау</h2>
    {event_rows_html}
    <h2>Ұйымдарды басқару</h2>
    {org_html}
    <h2>Мақұлдауды күткен заттар</h2>
    {share_html or '<div class="card">Күтіп тұрған ұсыныс жоқ.</div>'}
    """
    return page("Әкімші панелі", content)


@app.route("/admin/org/<int:org_id>/edit", methods=["POST"])
@admin_required
def edit_org(org_id):
    db = get_db()
    db.execute("""
        UPDATE organizations
        SET description=?,address=?,phone=?,volunteer_count=?
        WHERE id=?
    """, (
        request.form.get("description", "").strip(),
        request.form.get("address", "").strip(),
        request.form.get("phone", "").strip(),
        safe_int(request.form.get("volunteer_count"), 0, 0, 100000),
        org_id
    ))
    db.commit()
    flash("Ұйым ақпараты жаңартылды.")
    return redirect(url_for("admin"))


@app.route("/admin/org/<int:org_id>/toggle", methods=["POST"])
@admin_required
def toggle_org(org_id):
    active = 1 if request.form.get("active") == "1" else 0
    get_db().execute(
        "UPDATE organizations SET is_active=? WHERE id=?",
        (active, org_id)
    )
    get_db().commit()
    flash("Ұйым мәртебесі өзгертілді.")
    return redirect(url_for("admin"))


@app.route("/admin/event/<int:event_id>/toggle", methods=["POST"])
@admin_required
def toggle_event(event_id):
    active = 1 if request.form.get("active") == "1" else 0
    get_db().execute(
        "UPDATE events SET is_active=? WHERE id=?",
        (active, event_id)
    )
    get_db().commit()
    flash("Іс-шара мәртебесі өзгертілді.")
    return redirect(url_for("admin"))


@app.route("/admin/event/<int:event_id>/edit", methods=["POST"])
@admin_required
def edit_event(event_id):
    db = get_db()
    capacity = safe_int(request.form.get("capacity"), 20, 1, 10000)
    hours = safe_int(request.form.get("hours_value"), 2, 1, 100)
    joined = db.execute(
        "SELECT COUNT(*) FROM event_members WHERE event_id=?",
        (event_id,)
    ).fetchone()[0]

    if capacity < joined:
        flash(f"Орын санын {joined}-ден төмен түсіруге болмайды.")
    else:
        db.execute("""
            UPDATE events SET capacity=?,hours_value=? WHERE id=?
        """, (capacity, hours, event_id))
        db.commit()
        flash("Іс-шара ақпараты жаңартылды.")
    return redirect(url_for("admin"))


@app.route("/admin/attendance/<int:event_id>/<int:user_id>", methods=["POST"])
@admin_required
def mark_attendance(event_id, user_id):
    attended = 1 if request.form.get("attended") == "1" else 0
    db = get_db()
    db.execute("""
        UPDATE event_members SET attended=?
        WHERE event_id=? AND user_id=?
    """, (attended, event_id, user_id))

    if attended:
        existing = db.execute("""
            SELECT id FROM certificates WHERE event_id=? AND user_id=?
        """, (event_id, user_id)).fetchone()
        if not existing:
            db.execute("""
                INSERT INTO certificates(cert_no,user_id,event_id)
                VALUES(?,?,?)
            """, (secrets.token_hex(5).upper(), user_id, event_id))
    else:
        # Keep an already issued certificate record; attendance can be rechecked.
        pass

    db.commit()
    flash("Қатысу мәртебесі жаңартылды.")
    return redirect(url_for("admin"))


@app.route("/admin/share/<int:post_id>/approve", methods=["POST"])
@admin_required
def approve_share(post_id):
    get_db().execute(
        "UPDATE share_posts SET status='Мақұлданды' WHERE id=?",
        (post_id,)
    )
    get_db().commit()
    flash("Ұсыныс мақұлданды.")
    return redirect(url_for("admin"))

@app.errorhandler(403)
def forbidden(error):
    return page("Рұқсат жоқ", """
    <div class="card"><h1>403 — Рұқсат жоқ</h1>
    <p>Бұл бөлімге кіруге құқығыңыз жоқ.</p><a class="btn" href="/">Басты бет</a></div>
    """), 403


@app.errorhandler(404)
def not_found(error):
    return page("Бет табылмады", """
    <div class="card"><h1>404 — Бет табылмады</h1>
    <a class="btn" href="/">Басты бетке қайту</a></div>
    """), 404


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
