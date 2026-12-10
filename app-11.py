import os
import io
import html
import sqlite3
import secrets
from datetime import datetime
from functools import wraps

from flask import (
    Flask, g, request, redirect, url_for, session, flash,
    render_template_string, abort, send_file
)
from werkzeug.security import generate_password_hash, check_password_hash

# ------------------------------------------------------------
# Volunteer Hub — Қызылорда волонтерлер порталы
# ------------------------------------------------------------

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "volunteer_hub.db"))
SECRET_KEY = os.environ.get("SECRET_KEY", "change-this-secret-key-before-production")

app = Flask(__name__)
app.config["SECRET_KEY"] = SECRET_KEY
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def add_column_if_missing(db, table, column, definition):
    existing = [row["name"] for row in db.execute(f"PRAGMA table_info({table})")]
    if column not in existing:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        phone TEXT DEFAULT '',
        role TEXT NOT NULL DEFAULT 'user',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS organizations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        description TEXT DEFAULT '',
        address TEXT DEFAULT '',
        phone TEXT DEFAULT '',
        volunteer_count INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        description TEXT DEFAULT '',
        place TEXT DEFAULT '',
        event_date TEXT NOT NULL,
        capacity INTEGER NOT NULL DEFAULT 20,
        hours_value REAL NOT NULL DEFAULT 2,
        created_by INTEGER,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(created_by) REFERENCES users(id)
    );

    CREATE TABLE IF NOT EXISTS event_members (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        attended INTEGER NOT NULL DEFAULT 0,
        UNIQUE(event_id, user_id),
        FOREIGN KEY(event_id) REFERENCES events(id) ON DELETE CASCADE,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS animal_posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        author TEXT NOT NULL,
        phone TEXT NOT NULL,
        post_type TEXT NOT NULL,
        title TEXT NOT NULL,
        description TEXT NOT NULL,
        place TEXT DEFAULT '',
        status TEXT NOT NULL DEFAULT 'Белсенді',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS help_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        author TEXT NOT NULL,
        phone TEXT NOT NULL,
        title TEXT NOT NULL,
        description TEXT NOT NULL,
        place TEXT DEFAULT '',
        status TEXT NOT NULL DEFAULT 'Қаралуда',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE SET NULL
    );

    CREATE TABLE IF NOT EXISTS share_posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        author TEXT NOT NULL,
        phone TEXT NOT NULL,
        item_name TEXT NOT NULL,
        description TEXT NOT NULL,
        place TEXT DEFAULT '',
        status TEXT NOT NULL DEFAULT 'Күту',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE SET NULL
    );

    CREATE TABLE IF NOT EXISTS certificates (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cert_no TEXT NOT NULL UNIQUE,
        user_id INTEGER NOT NULL,
        event_id INTEGER NOT NULL,
        issued_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(user_id, event_id),
        FOREIGN KEY(user_id) REFERENCES users(id),
        FOREIGN KEY(event_id) REFERENCES events(id)
    );
    """)

    # Бұрынғы деректерді сақтай отырып, қажет бағандарды толықтыру.
    add_column_if_missing(db, "events", "hours_value", "REAL NOT NULL DEFAULT 2")
    add_column_if_missing(db, "event_members", "attended", "INTEGER NOT NULL DEFAULT 0")

    admin_email = os.environ.get("ADMIN_EMAIL", "admin@volunteer.kz").lower()
    admin_password = os.environ.get("ADMIN_PASSWORD", "ChangeMe123!")
    admin = db.execute("SELECT id FROM users WHERE email=?", (admin_email,)).fetchone()
    if not admin:
        db.execute(
            "INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,?)",
            ("Volunteer Hub әкімшісі", admin_email,
             generate_password_hash(admin_password), "admin")
        )

    organizations = [
        ("«Волонтеры Кызылорды» қоғамдық қоры",
         "Әлеуметтік көмек, қайырымдылық және қоғамдық жобалар.",
         "Қызылорда қаласы, С. Төлыбеков көшесі, 2Б", "87770000111", 120),
        ("Облыстық волонтерлер фронт-офисі",
         "Волонтерлік бастамаларды үйлестіру және еріктілерге қолдау көрсету.",
         "Қызылорда қаласы, Сол жағалау, 15А", "87770000022", 65),
        ("Жастар ресурстық орталығы",
         "Жастар бастамалары, қоғамдық акциялар және еріктілер қозғалысы.",
         "Қызылорда қаласы", "87770000011", 105),
        ("Қызылорда қалалық жастар ұйымы",
         "Қоғамдық іс-шаралар мен жастар жобаларын ұйымдастыру.",
         "Қызылорда қаласы", "87770000006", 85),
        ("«Бесарық» еріктілер тобы",
         "Ауыл тұрғындарына көмек және ауылды дамыту бастамалары.",
         "Қызылорда облысы, Сырдария ауданы, Бесарық ауылы",
         "87770000002", 160),
        ("Жануарларды қорғау еріктілері",
         "Жануарларға қамқорлық, уақытша көмек және ақпарат тарату.",
         "Қызылорда қаласы", "87770000001", 130),
        (
         "«Әділет» еріктілер ұйымы",
         "Құқықтық сауаттылықты арттыру, жастарға ақпараттық көмек көрсету және қоғамдық бастамаларды қолдау.",
         "Қызылорда қаласы",
         "87770007777",
         100
        ),
        (
        "«Мейірім» қайырымдылық еріктілер тобы",
        "Әлеуметтік жағдайы төмен отбасыларға, қарт адамдарға және балаларға көмек көрсету.",
        "Қызылорда қаласы",
        "87770000112",
        150
        ),
    ]
    for org in organizations:
        db.execute("""
            INSERT OR IGNORE INTO organizations
            (name,description,address,phone,volunteer_count)
            VALUES(?,?,?,?,?)
        """, org)

    # Бұлар — ұйымдастырушымен расталуы тиіс үлгі іс-шаралар.
    sample_events = [
        ("Жан-жануарларға көмек", "Жануарларға азық жеткізу және қамқорлық туралы ақпарат тарату. Үлгі жоспар: ұйымдастырушымен растаңыз.", "Қызылорда қаласы", "2026-12-05", 30, 3),
        ("Таза Қызылорда", "Қоғамдық аумақты тазарту және экологиялық мәдениетті насихаттау. Үлгі жоспар.", "Қызылорда қаласы", "2026-12-07", 40, 3),
        ("Қарттарға қамқорлық", "Қарт адамдарға тұрмыстық және әлеуметтік қолдау көрсету. Үлгі жоспар.", "Қызылорда қаласы", "2026-12-10", 20, 2),
        ("Мейірімділік керуені", "Киім-кешек, кітап және қажетті заттарды жинау акциясы. Үлгі жоспар.", "Қызылорда қаласы", "2026-12-12", 35, 3),
        ("Балаларға біліммен көмек", "Балаларға сабақ оқуға және кітап оқуға көмектесу. Үлгі жоспар.", "Қызылорда қаласы", "2026-12-15", 25, 2),
        ("Бесарық жастары", "Ауыл аумағын абаттандыру және қайырымдылық бастамалары. Үлгі жоспар.", "Қызылорда облысы, Сырдария ауданы, Бесарық ауылы", "2026-12-18", 50, 4),
        ("Жасыл аула", "Ағаштар мен гүлдерді күту, аула аумағын ретке келтіру. Үлгі жоспар.", "Қызылорда қаласы", "2026-12-20", 25, 2),
        ("Қайырымдылық жәрмеңкесі", "Қолдануға жарамды заттарды сұрыптап, мұқтаж жандарға бағыттау. Үлгі жоспар.", "Қызылорда қаласы", "2026-12-23", 30, 3),
        ("Сырдария жағалауын тазарту", "Өзен жағалауында экологиялық тазалық акциясын өткізу. Үлгі жоспар.", "Қызылорда қаласы, Сырдария жағалауы", "2026-12-26", 35, 3),
        ("Жақсылық эстафетасы", "Қоғамға пайдалы шағын істер мен қайырымдылық бастамаларын ұйымдастыру. Үлгі жоспар.", "Қызылорда қаласы", "2026-12-29", 40, 2),
    ]
    for event in sample_events:
        db.execute("""
            INSERT INTO events(title,description,place,event_date,capacity,hours_value)
            SELECT ?,?,?,?,?,?
            WHERE NOT EXISTS (SELECT 1 FROM events WHERE title=?)
        """, event + (event[0],))

    db.commit()
    db.close()


def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    return get_db().execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            flash("Бұл бөлімге кіру үшін жүйеге кіріңіз.", "warning")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user or user["role"] != "admin":
            abort(403)
        return fn(*args, **kwargs)
    return wrapper


def page(title, content):
    user = current_user()
    return render_template_string(BASE, title=title, content=content, user=user)


BASE = r"""
<!doctype html>
<html lang="kk">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ title }} — Volunteer Hub</title>
<style>
:root{--navy:#071b35;--navy2:#0b2a4d;--blue:#1688e8;--blue2:#25a7f5;--green:#38c95b;--red:#e05252;--ink:#f4f8ff;--muted:#b7c9df;--panel:#102d4d;--line:#294968}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;font-family:Arial,sans-serif;background:radial-gradient(ellipse at 15% 0%,#123b65 0%,#091f3b 42%,#06172d 100%);color:var(--ink);min-height:100vh}
header{position:sticky;top:0;z-index:100;background:rgba(5,23,45,.96);backdrop-filter:blur(12px);border-bottom:1px solid #244568;color:white;padding:15px 4%;display:flex;justify-content:space-between;align-items:center;gap:14px;flex-wrap:wrap;box-shadow:0 8px 28px #020b18a8}
header a{color:#f4f8ff;text-decoration:none;margin:0 3px;font-size:14px;transition:background .2s,color .2s,transform .2s}
header a:hover{color:#8ed5ff}
.brand{font-weight:800;font-size:22px;letter-spacing:.2px;white-space:nowrap}
nav{display:flex;flex-wrap:wrap;gap:5px;align-items:center}
nav a{padding:9px 11px;border-radius:10px}
nav a:hover{background:#173d64;transform:translateY(-1px)}
main{max-width:1160px;margin:28px auto;padding:0 18px;min-height:70vh}
.hero{position:relative;isolation:isolate;overflow:hidden;background:linear-gradient(112deg,#092544 0%,#0d3761 55%,#075b91 100%);color:white;padding:48px 38px;border:1px solid #2d6590;border-radius:24px;margin-bottom:22px;box-shadow:0 18px 48px #020b1880}
.hero:after{content:"♡";position:absolute;z-index:-1;right:6%;top:50%;transform:translateY(-55%);font-size:clamp(150px,25vw,285px);line-height:1;color:#7dd3fc20;text-shadow:0 0 45px #42b9ff35}
.hero h1{font-size:clamp(30px,4vw,48px);line-height:1.12;max-width:650px;margin:0 0 14px;font-weight:800;letter-spacing:-.7px}
.hero p{line-height:1.7;color:#d8e9fb;max-width:650px;font-size:16px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(235px,1fr));gap:16px}
.card{position:relative;background:linear-gradient(145deg,rgba(20,54,87,.98),rgba(12,38,66,.98));color:#f4f8ff;padding:21px;border:1px solid #315574;border-radius:19px;box-shadow:0 10px 28px #020b1855;margin-bottom:15px;transition:transform .22s,border-color .22s,box-shadow .22s}
.card:hover{transform:translateY(-3px);border-color:#4a9bd0;box-shadow:0 15px 32px #020b1877}
.card h2,.card h3{margin-top:0;color:#f5f9ff}
.card p{color:#d1dfef;line-height:1.6}
.muted{color:var(--muted);font-size:14px}
.btn,button{display:inline-flex;align-items:center;justify-content:center;gap:7px;background:linear-gradient(135deg,#1688e8,#0872c7);color:#fff;border:1px solid #55b7f4;border-radius:12px;padding:11px 18px;text-decoration:none;cursor:pointer;font-size:14px;font-weight:700;min-height:42px;box-shadow:0 5px 15px #001a3380;transition:transform .18s,filter .18s,box-shadow .18s}
.btn:hover,button:hover{filter:brightness(1.13);transform:translateY(-2px);box-shadow:0 8px 20px #001a33a8}
.btn:active,button:active{transform:translateY(0)}
.btn:focus-visible,button:focus-visible,a:focus-visible,input:focus-visible,textarea:focus-visible,select:focus-visible{outline:3px solid #7dd3fc;outline-offset:3px}
.btn.secondary{background:linear-gradient(135deg,#34516f,#243d59);border-color:#58738f}
.btn.green{background:linear-gradient(135deg,#39c95d,#168b50);border-color:#70e38a}
.btn.red{background:linear-gradient(135deg,#e05252,#b42335);border-color:#f18a8a}
input,textarea,select{width:100%;padding:12px 13px;background:#091f38;color:#f4f8ff;border:1px solid #355574;border-radius:11px;margin:7px 0 14px;font:inherit}
input::placeholder,textarea::placeholder{color:#8fa8c2}
input:focus,textarea:focus,select:focus{border-color:#36a8f3;outline:none;box-shadow:0 0 0 3px #1688e833}
select option{background:#0b2542;color:white}
textarea{min-height:105px;resize:vertical}
label{font-weight:700;font-size:14px;color:#e5f1ff}
form.inline{display:inline}
.flash{padding:13px 15px;border-radius:12px;background:#173d61;color:#e8f5ff;border:1px solid #3b729e;margin:10px 0}
table{width:100%;border-collapse:collapse;background:#102d4d;color:#f4f8ff;border:1px solid #315574;border-radius:13px;overflow:hidden}
td,th{padding:12px;border-bottom:1px solid #294968;text-align:left}
th{background:#173d61;color:#dff2ff}
tr:hover td{background:#173957}
.stat{font-size:32px;font-weight:800;color:#65c4ff;letter-spacing:-.5px}
footer{text-align:center;padding:28px 18px;color:#a9bfd7;border-top:1px solid #1b3b5c;margin-top:25px}
.badge{display:inline-block;padding:6px 10px;border-radius:30px;background:#173f65;color:#c9ebff;border:1px solid #32658d;font-size:12px;font-weight:700}
#vh-bot-toggle{position:fixed;right:20px;bottom:20px;z-index:9999;border:1px solid #70c9ff;border-radius:30px;padding:14px 20px;background:linear-gradient(135deg,#1688e8,#075b9e);color:#fff;box-shadow:0 8px 24px #0007;font-weight:800}
#vh-bot-panel{display:none;position:fixed;right:18px;bottom:82px;width:min(360px,calc(100vw - 36px));max-height:72vh;overflow:auto;z-index:9999;background:#102d4d;color:#f4f8ff;border:1px solid #47769d;border-radius:18px;box-shadow:0 12px 36px #0009;padding:17px}
#vh-bot-panel h3{margin:0 0 8px;color:#fff}
#vh-bot-panel .muted{color:#c2d5e8}
#vh-bot-answer{display:none;background:#0a2039;color:#e8f4ff;border:1px solid #315574;border-radius:12px;padding:13px;line-height:1.55;white-space:pre-wrap;margin-top:10px}
#vh-bot-close{float:right;background:#34516f;border-color:#58738f;padding:7px 12px;min-height:34px}
@media(max-width:700px){header{position:relative;display:block;padding:14px 16px}.brand{display:inline-block;margin-bottom:8px}nav{margin-top:8px;gap:4px}nav a{font-size:13px;padding:8px 9px}main{margin:18px auto;padding:0 13px}.hero{padding:28px 22px;border-radius:18px}.hero h1{font-size:29px}.hero p{font-size:14px}.grid{grid-template-columns:1fr}.card{padding:18px}td,th{padding:8px;font-size:12px}#vh-bot-toggle{right:13px;bottom:13px}}
</style>
</head>
<body>
<header>
 <a class="brand" href="{{ url_for('index') }}">Volunteer Hub</a>
 <nav>
  <a href="{{ url_for('events') }}">Іс-шаралар</a>
  <a href="{{ url_for('organizations') }}">Ұйымдар</a>
  <a href="{{ url_for('animals') }}">Жануарларға көмек</a>
  <a href="{{ url_for('help_posts') }}">Көмек сұрау</a>
  <a href="{{ url_for('share_posts') }}">Заттар беру</a>
  <a href="{{ url_for('stats') }}">Статистика</a>
  {% if user %}
   <a href="{{ url_for('profile') }}">Профиль</a>
   {% if user.role == 'admin' %}<a href="{{ url_for('admin') }}">Әкімші</a>{% endif %}
   <a href="{{ url_for('logout') }}">Шығу</a>
  {% else %}
   <a href="{{ url_for('login') }}">Кіру</a><a href="{{ url_for('register') }}">Тіркелу</a>
  {% endif %}
 </nav>
</header>
<main>
{% with messages = get_flashed_messages(with_categories=true) %}
 {% for category,message in messages %}<div class="flash">{{ message }}</div>{% endfor %}
{% endwith %}
{{ content|safe }}
</main>
<footer>Volunteer Hub · Қызылорда волонтерлер порталы</footer>

<style>
#vh-bot-toggle{position:fixed;right:18px;bottom:18px;z-index:9999;border:0;border-radius:50px;padding:14px 18px;background:#17324d;color:#fff;box-shadow:0 5px 20px #0003;font-weight:bold}
#vh-bot-panel{display:none;position:fixed;right:18px;bottom:78px;width:min(350px,calc(100vw - 36px));max-height:72vh;overflow:auto;z-index:9999;background:#fff;border:1px solid #d0d5dd;border-radius:16px;box-shadow:0 8px 30px #0003;padding:16px}
#vh-bot-panel h3{margin:0 0 8px;color:#17324d}
#vh-bot-panel select{margin:8px 0;width:100%}
#vh-bot-answer{display:none;background:#f3f6fb;border-radius:10px;padding:12px;line-height:1.5;white-space:pre-wrap;margin-top:10px}
#vh-bot-close{float:right;background:#475467;padding:5px 10px}
</style>
<button id="vh-bot-toggle" type="button" aria-label="Көмекші бот">💬 Көмекші</button>
<section id="vh-bot-panel" aria-label="Volunteer Hub көмекші боты">
  <button id="vh-bot-close" type="button">Жабу</button>
  <h3>Volunteer Hub көмекшісі</h3>
  <p class="muted">Төмендегі 30 сұрақтың бірін таңдаңыз. Жауабы осында шығады.</p>
  <label for="vh-bot-question">Сұрақты таңдаңыз</label>
  <select id="vh-bot-question">
    <option value="">— Сұрақты таңдаңыз —</option>
  </select>
  <div id="vh-bot-answer" role="status" aria-live="polite"></div>
</section>
<script>
(function(){
  const qa = [
    ["Volunteer Hub деген не?","Volunteer Hub — Қызылорда қаласы мен облысындағы волонтерлік ұйымдар, іс-шаралар және көмек бастамалары туралы ақпарат беретін портал."],
    ["Қалай волонтер боламын?","«Тіркелу» бөліміне кіріп, аты-жөніңізді, email және құпиясөзді енгізіңіз. Тіркелген соң жүйеге кіре аласыз."],
    ["Сайтқа қалай тіркелемін?","Жоғарғы мәзірден «Тіркелу» батырмасын басыңыз. Міндетті өрістерді толтырып, тіркелуді аяқтаңыз."],
    ["Жүйеге қалай кіремін?","«Кіру» бөлімінде тіркелген email мен құпиясөзіңізді енгізіңіз."],
    ["Құпиясөзімді ұмытып қалсам не істеймін?","Қазір сайтта құпиясөзді автоматты қалпына келтіру функциясы жоқ. Әкімшіге хабарласып, құпиясөзді жаңартуды сұраңыз."],
    ["Іс-шараларды қайдан көремін?","Мәзірдегі «Іс-шаралар» бөліміне өтіңіз. Онда атауы, сипаттамасы, күні, орны және бос орын саны көрсетіледі."],
    ["Іс-шараға қалай тіркелемін?","Алдымен жүйеге кіріңіз. «Іс-шаралар» бөлімінен қалаған іс-шараны тауып, «Қатысу» батырмасын басыңыз."],
    ["Іс-шарада орын қалмаған болса ше?","Орын саны толса, сайт «Орын жоқ» деп көрсетеді. Басқа іс-шараны таңдауға немесе кейін бос орын бар-жоғын тексеруге болады."],
    ["Бір іс-шараға екі рет тіркеле аламын ба?","Жоқ. Бір аккаунт бір іс-шараға бір рет қана тіркеле алады."],
    ["Жаңа іс-шараны қалай ұсынамын?","Жүйеге кіріп, «Іс-шаралар» бетінде жаңа іс-шара ұсыну формасын толтырыңыз. Ұсынылған ақпаратты ұйымдастырушылар тексеруі керек."],
    ["Іс-шараға қатысқанымды кім растайды?","Әкімші қатысушылар тізімінен сіздің қатысуыңызды растайды."],
    ["Сертификатты қалай аламын?","Іс-шараға тіркеліп, оған қатысқаныңызды әкімші растағаннан кейін профиліңізден PDF сертификатты жүктей аласыз."],
    ["Сертификатты қайдан жүктеймін?","Профильге кіріп, «Менің іс-шараларым» кестесіндегі «PDF сертификат» сілтемесін басыңыз."],
    ["Сертификаттың шынайылығын қалай тексеремін?","Сертификаттағы тексеру сілтемесін ашыңыз. Сайт сертификат нөмірі бойынша мәліметті көрсетеді."],
    ["Волонтерлік сағаттар қалай есептеледі?","Сағат саны іс-шара карточкасында көрсетіледі және қатысу әкімшімен расталғанда профильдегі есепке қосылады."],
    ["Ұйымдар тізімін қайдан табамын?","Мәзірдегі «Ұйымдар» бөліміне кіріңіз. Онда ұйымдардың сипаттамасы мен орналасқан жері көрсетіледі."],
    ["Ұйымға қалай хабарласамын?","Ұйым карточкасындағы байланыс ақпаратын қараңыз. Кейбір байланыс деректері нақтылануды қажет етуі мүмкін."],
    ["Жануарларға көмек бөлімінде не істеуге болады?","«Жануарларға көмек» бөлімінде жоғалған немесе табылған жануар, асырап алу және көмек қажет екені туралы хабарландыру жариялауға болады."],
    ["Жануар туралы хабарландыруды қалай жариялаймын?","«Жануарларға көмек» бетіне кіріп, аты-жөніңізді, байланыс телефонын, хабарландыру түрін, тақырып пен сипаттаманы толтырыңыз."],
    ["Жоғалған жануар туралы хабарлай аламын ба?","Иә. Хабарландыру түрінен «Жоғалған жануар» нұсқасын таңдап, сипаттамасын және табылған жерін жазыңыз."],
    ["Табылған жануар туралы қалай жазамын?","Хабарландыру түрінен «Табылған жануар» дегенді таңдаңыз. Қай жерде және қашан табылғанын сипаттаңыз."],
    ["Көмек сұрауын қалай жариялаймын?","Алдымен жүйеге кіріңіз. «Көмек сұрау» бөліміне өтіп, тақырып, сипаттама, байланыс телефоны және орналасқан жерін енгізіңіз."],
    ["Көмек сұрауын кім көре алады?","Жарияланған және жабылмаған көмек сұраулары сайттың «Көмек сұрау» бөлімінде көрсетіледі."],
    ["Қандай заттарды тегін ұсынуға болады?","Жарамды киім-кешек, аяқкиім, кітап, ойыншық және тұрмыстық заттарды ұсынуға болады."],
    ["Затты қалай ұсынуға болады?","Жүйеге кіріп, «Заттар беру» бөліміне өтіңіз. Зат атауын, сипаттамасын, телефон мен орналасқан жерін толтырыңыз."],
    ["Мен ұсынған зат неге бірден көрінбейді?","Зат туралы ұсыныс алдымен әкімші тексеруіне жіберіледі. Әкімші жариялағаннан кейін ғана баршаға көрінеді."],
    ["Статистиканы қайдан көремін?","Мәзірдегі «Статистика» бөлімі сайттағы еріктілер, іс-шаралар, тіркелулер және расталған қатысу санын көрсетеді."],
    ["Профильден қандай ақпарат көремін?","Профильде аты-жөніңіз, email, телефон, расталған волонтерлік сағаттар және тіркелген іс-шараларыңыз көрсетіледі."],
    ["Әкімші панеліне кім кіре алады?","Әкімші панеліне тек әкімші рөлі берілген аккаунт кіре алады. Қарапайым пайдаланушыға бұл бөлім қолжетімсіз."],
    ["Қауіпсіздік үшін нені ескеру керек?","Құпиясөзді ешкімге бермеңіз. Жануарға көмектесу немесе зат алу кезінде жеке қауіпсіздікті сақтап, кездесуді қоғамдық жерде және сенімді ересек адамның қатысуымен ұйымдастырыңыз."]
  ];

  const toggle = document.getElementById("vh-bot-toggle");
  const panel = document.getElementById("vh-bot-panel");
  const close = document.getElementById("vh-bot-close");
  const select = document.getElementById("vh-bot-question");
  const answer = document.getElementById("vh-bot-answer");
  if (!toggle || !panel || !close || !select || !answer) return;

  qa.forEach((item, index) => {
    const option = document.createElement("option");
    option.value = String(index);
    option.textContent = (index + 1) + ". " + item[0];
    select.appendChild(option);
  });

  toggle.addEventListener("click", () => {
    panel.style.display = panel.style.display === "block" ? "none" : "block";
  });
  close.addEventListener("click", () => { panel.style.display = "none"; });
  select.addEventListener("change", () => {
    if (select.value === "") {
      answer.style.display = "none";
      answer.textContent = "";
      return;
    }
    answer.textContent = qa[Number(select.value)][1];
    answer.style.display = "block";
  });
})();
</script>

</body></html>
"""


@app.route("/")
def index():
    db = get_db()
    event_count = db.execute("SELECT COUNT(*) n FROM events").fetchone()["n"]
    org_count = db.execute("SELECT COUNT(*) n FROM organizations").fetchone()["n"]
    volunteer_count = db.execute("SELECT COUNT(*) n FROM users WHERE role='user'").fetchone()["n"]
    content = f"""
    <section class="hero">
      <h1>Жақсылық бірге жасалады!</h1>
      <p>Volunteer Hub — Қызылорда қаласы мен облысындағы волонтерлік іс-шараларды,
      ұйымдарды және көмек бастамаларын біріктіретін портал.</p>
      <a class="btn green" href="{url_for('events')}">Іс-шараларды көру</a>
      <a class="btn secondary" href="{url_for('register')}">Ерікті болу</a>
    </section>
    <div class="grid">
      <div class="card"><div class="stat">{event_count}</div><div>Іс-шара</div></div>
      <div class="card"><div class="stat">{org_count}</div><div>Ұйым</div></div>
      <div class="card"><div class="stat">{volunteer_count}</div><div>Тіркелген ерікті</div></div>
    </div>
    <div class="grid">
      <div class="card"><h3>🐾 Жануарларға көмек</h3><p>Жануар туралы хабарландыру жариялаңыз немесе көмек ұсыныңыз.</p><a class="btn" href="{url_for('animals')}">Ашу</a></div>
      <div class="card"><h3>🤝 Көмек сұрау</h3><p>Қоғамдастыққа қажетті көмек туралы хабарлаңыз.</p><a class="btn" href="{url_for('help_posts')}">Ашу</a></div>
      <div class="card"><h3>🎁 Заттар беру</h3><p>Артық киім, кітап және басқа да жарамды заттарды ұсыныңыз.</p><a class="btn" href="{url_for('share_posts')}">Ашу</a></div>
    </div>"""
    return page("Басты бет", content)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        if not name or not email or len(password) < 6:
            flash("Аты-жөніңізді, email және кемінде 6 таңбалы құпиясөзді енгізіңіз.", "warning")
        else:
            try:
                get_db().execute(
                    "INSERT INTO users(name,email,password_hash,phone) VALUES(?,?,?,?)",
                    (name, email, generate_password_hash(password), phone)
                )
                get_db().commit()
                flash("Тіркелу сәтті аяқталды. Енді жүйеге кіріңіз.", "success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("Бұл email бұрын тіркелген.", "warning")
    return page("Тіркелу", """
    <div class="card"><h2>Ерікті ретінде тіркелу</h2>
    <form method="post">
      <label>Аты-жөні</label><input name="name" required>
      <label>Email</label><input type="email" name="email" required>
      <label>Телефон</label><input name="phone">
      <label>Құпиясөз (кемінде 6 таңба)</label><input type="password" name="password" minlength="6" required>
      <button>Тіркелу</button>
    </form></div>""")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            flash("Жүйеге сәтті кірдіңіз.", "success")
            return redirect(url_for("index"))
        flash("Email немесе құпиясөз қате.", "warning")
    return page("Кіру", """
    <div class="card"><h2>Жүйеге кіру</h2><form method="post">
      <label>Email</label><input type="email" name="email" required>
      <label>Құпиясөз</label><input type="password" name="password" required>
      <button>Кіру</button>
    </form></div>""")


@app.route("/logout")
def logout():
    session.clear()
    flash("Жүйеден шықтыңыз.", "success")
    return redirect(url_for("index"))


@app.route("/organizations")
def organizations():
    rows = get_db().execute("SELECT * FROM organizations ORDER BY name").fetchall()
    cards = "".join(
        f"""<div class="card"><h3>{r['name']}</h3><p>{r['description']}</p>
        <p>📍 {r['address']}</p><p>☎ {r['phone']}</p>
        <span class="badge">Еріктілер саны: {r['volunteer_count']}</span></div>"""
        for r in rows
    )
    return page("Ұйымдар", "<h2>Волонтерлік ұйымдар</h2><div class='grid'>" + cards + "</div>")


@app.route("/events", methods=["GET", "POST"])
def events():
    db = get_db()
    user = current_user()
    if request.method == "POST":
        if not user:
            return redirect(url_for("login"))
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        place = request.form.get("place", "").strip()
        event_date = request.form.get("event_date", "").strip()
        try:
            capacity = int(request.form.get("capacity", "0"))
            hours_value = float(request.form.get("hours_value", "2"))
            datetime.strptime(event_date, "%Y-%m-%d")
            if not title or capacity < 1 or hours_value < 0:
                raise ValueError
            db.execute("""INSERT INTO events(title,description,place,event_date,capacity,hours_value,created_by)
                          VALUES(?,?,?,?,?,?,?)""",
                       (title, description, place, event_date, capacity, hours_value, user["id"]))
            db.commit()
            flash("Іс-шара қосылды.", "success")
            return redirect(url_for("events"))
        except (ValueError, TypeError):
            flash("Мәліметтерді дұрыс толтырыңыз.", "warning")

    rows = db.execute("""
      SELECT e.*,
      (SELECT COUNT(*) FROM event_members m WHERE m.event_id=e.id) AS joined,
      (SELECT COUNT(*) FROM event_members m WHERE m.event_id=e.id AND m.user_id=?) AS is_joined
      FROM events e ORDER BY e.event_date,e.id
    """, (user["id"] if user else -1,)).fetchall()
    cards = ""
    for e in rows:
        full = e["joined"] >= e["capacity"]
        action = ""
        if user and e["is_joined"]:
            action = "<span class='badge'>Сіз тіркелгенсіз</span>"
        elif user and not full:
            action = f"""<form class="inline" method="post" action="{url_for('join_event',event_id=e['id'])}">
            <button class="green">Қатысу</button></form>"""
        elif full:
            action = "<span class='badge'>Орын жоқ</span>"
        else:
            action = f"<a class='btn' href='{url_for('login')}'>Кіру</a>"
        cards += f"""<div class="card"><h3>{e['title']}</h3><p>{e['description']}</p>
        <p>📅 {e['event_date']} · 📍 {e['place']}</p>
        <p>Бос орын: {max(0,e['capacity']-e['joined'])} / {e['capacity']} · Сағат: {e['hours_value']}</p>{action}</div>"""
    form = ""
    if user:
        form = f"""<div class="card"><h3>Жаңа іс-шара ұсыну</h3><form method="post">
        <label>Атауы</label><input name="title" required>
        <label>Сипаттамасы</label><textarea name="description" required></textarea>
        <label>Өтетін орны</label><input name="place" required>
        <label>Күні</label><input type="date" name="event_date" required>
        <label>Қатысушы саны</label><input type="number" name="capacity" min="1" value="20" required>
        <label>Еріктілік сағаты</label><input type="number" name="hours_value" min="0" step="0.5" value="2">
        <button>Іс-шара қосу</button></form></div>"""
    return page("Іс-шаралар", "<h2>Волонтерлік іс-шаралар</h2>" + form + "<div class='grid'>" + cards + "</div>")


@app.route("/event/<int:event_id>/join", methods=["POST"])
@login_required
def join_event(event_id):
    db = get_db()
    event = db.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone()
    if not event:
        abort(404)
    joined = db.execute("SELECT COUNT(*) n FROM event_members WHERE event_id=?", (event_id,)).fetchone()["n"]
    if joined >= event["capacity"]:
        flash("Бұл іс-шарада бос орын қалмады.", "warning")
    else:
        try:
            db.execute("INSERT INTO event_members(event_id,user_id) VALUES(?,?)",
                       (event_id, current_user()["id"]))
            db.commit()
            flash("Іс-шараға тіркелдіңіз.", "success")
        except sqlite3.IntegrityError:
            flash("Сіз бұл іс-шараға бұрын тіркелгенсіз.", "warning")
    return redirect(url_for("events"))


@app.route("/animals", methods=["GET", "POST"])
def animals():
    db = get_db()
    if request.method == "POST":
        values = [request.form.get(k, "").strip() for k in
                  ("author", "phone", "post_type", "title", "description", "place")]
        if not all(values[:5]):
            flash("Міндетті жолдарды толтырыңыз.", "warning")
        else:
            db.execute("""INSERT INTO animal_posts(author,phone,post_type,title,description,place)
                          VALUES(?,?,?,?,?,?)""", values)
            db.commit()
            flash("Хабарландыру жарияланды.", "success")
            return redirect(url_for("animals"))
    rows = db.execute("SELECT * FROM animal_posts WHERE status='Белсенді' ORDER BY id DESC").fetchall()
    cards = "".join(
        f"""<div class="card"><span class="badge">{r['post_type']}</span><h3>{r['title']}</h3>
        <p>{r['description']}</p><p>📍 {r['place']}</p><p>Байланыс: {r['author']} · {r['phone']}</p></div>"""
        for r in rows
    ) or "<div class='card'>Әзірге хабарландыру жоқ. Алғашқы хабарландыруды жариялаңыз.</div>"
    form = """<div class="card"><h3>Жануар туралы хабарландыру</h3><form method="post">
    <label>Аты-жөніңіз</label><input name="author" required>
    <label>Телефон</label><input name="phone" required>
    <label>Хабарландыру түрі</label><select name="post_type"><option>Көмек керек</option><option>Жоғалған жануар</option><option>Табылған жануар</option><option>Үй жануарын асырап алу</option></select>
    <label>Тақырып</label><input name="title" required>
    <label>Сипаттамасы</label><textarea name="description" required></textarea>
    <label>Орналасқан жері</label><input name="place">
    <button>Жариялау</button></form></div>"""
    return page("Жануарларға көмек", "<h2>Жан-жануарларға көмек</h2>" + form + "<div class='grid'>" + cards + "</div>")


@app.route("/help", methods=["GET", "POST"])
@login_required
def help_posts():
    db = get_db()
    user = current_user()
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        phone = request.form.get("phone", "").strip() or user["phone"]
        place = request.form.get("place", "").strip()
        if title and description and phone:
            db.execute("""INSERT INTO help_requests(user_id,author,phone,title,description,place)
                          VALUES(?,?,?,?,?,?)""",
                       (user["id"], user["name"], phone, title, description, place))
            db.commit()
            flash("Көмек сұрауы жарияланды.", "success")
            return redirect(url_for("help_posts"))
        flash("Тақырып, сипаттама және телефон қажет.", "warning")
    rows = db.execute("SELECT * FROM help_requests WHERE status!='Жабылды' ORDER BY id DESC").fetchall()
    cards = "".join(
        f"""<div class="card"><h3>{r['title']}</h3><p>{r['description']}</p>
        <p>📍 {r['place']} · ☎ {r['phone']}</p><span class="badge">{r['status']}</span></div>"""
        for r in rows
    ) or "<div class='card'>Әзірге көмек сұрауы жоқ.</div>"
    form = """<div class="card"><h3>Көмек сұрауын жариялау</h3><form method="post">
    <label>Тақырып</label><input name="title" required><label>Сипаттама</label><textarea name="description" required></textarea>
    <label>Байланыс телефоны</label><input name="phone"><label>Орналасқан жері</label><input name="place">
    <button>Жариялау</button></form></div>"""
    return page("Көмек сұрау", "<h2>Көмек сұраулары</h2>" + form + "<div class='grid'>" + cards + "</div>")


@app.route("/share", methods=["GET", "POST"])
@login_required
def share_posts():
    db = get_db()
    user = current_user()
    if request.method == "POST":
        item = request.form.get("item_name", "").strip()
        desc = request.form.get("description", "").strip()
        phone = request.form.get("phone", "").strip() or user["phone"]
        place = request.form.get("place", "").strip()
        if item and desc and phone:
            db.execute("""INSERT INTO share_posts(user_id,author,phone,item_name,description,place)
                          VALUES(?,?,?,?,?,?)""",
                       (user["id"], user["name"], phone, item, desc, place))
            db.commit()
            flash("Ұсыныс әкімші тексеруіне жіберілді.", "success")
            return redirect(url_for("share_posts"))
        flash("Зат атауы, сипаттамасы және телефон қажет.", "warning")
    rows = db.execute("SELECT * FROM share_posts WHERE status='Жарияланды' ORDER BY id DESC").fetchall()
    cards = "".join(
        f"""<div class="card"><h3>{r['item_name']}</h3><p>{r['description']}</p>
        <p>📍 {r['place']} · Байланыс: {r['author']} · {r['phone']}</p></div>"""
        for r in rows
    ) or "<div class='card'>Әзірге ұсынылған заттар жоқ.</div>"
    form = """<div class="card"><h3>Зат ұсыну</h3><form method="post">
    <label>Зат атауы</label><input name="item_name" placeholder="Мысалы: қысқы киім, кітап" required>
    <label>Сипаттамасы</label><textarea name="description" required></textarea>
    <label>Телефон</label><input name="phone"><label>Орналасқан жері</label><input name="place">
    <button>Ұсыну</button></form></div>"""
    return page("Заттар беру", "<h2>Киім-кешек және заттар беру</h2>" + form + "<div class='grid'>" + cards + "</div>")


@app.route("/profile")
@login_required
def profile():
    user = current_user()
    db = get_db()
    joined = db.execute("""
      SELECT e.*,m.attended FROM event_members m JOIN events e ON e.id=m.event_id
      WHERE m.user_id=? ORDER BY e.event_date
    """, (user["id"],)).fetchall()
    hours = sum(float(r["hours_value"]) for r in joined if r["attended"])
    items = "".join(
        f"""<tr><td>{r['title']}</td><td>{r['event_date']}</td>
        <td>{'Қатысты' if r['attended'] else 'Тіркелген'}</td>
        <td>{f"<a href='{url_for('certificate_pdf',event_id=r['id'])}'>PDF сертификат</a>" if r['attended'] else 'Қатысқаны расталған соң беріледі'}</td></tr>"""
        for r in joined
    ) or "<tr><td colspan='4'>Сіз әлі іс-шараға тіркелмедіңіз.</td></tr>"
    return page("Профиль", f"""<div class="card"><h2>{user['name']}</h2>
    <p>Email: {user['email']} · Телефон: {user['phone']}</p>
    <p>Расталған волонтерлік сағат: <b>{hours}</b></p></div>
    <div class="card"><h3>Менің іс-шараларым</h3><table><tr><th>Іс-шара</th><th>Күні</th><th>Мәртебе</th><th>Сертификат</th></tr>{items}</table></div>""")


@app.route("/certificate/<int:event_id>.pdf")
@login_required
def certificate_pdf(event_id):
    user = current_user()
    db = get_db()
    member = db.execute("""
      SELECT m.attended,e.title,e.event_date,e.hours_value
      FROM event_members m JOIN events e ON e.id=m.event_id
      WHERE m.event_id=? AND m.user_id=?
    """, (event_id, user["id"])).fetchone()
    if not member or not member["attended"]:
        flash("Сертификат іс-шараға қатысу әкімшімен расталғаннан кейін қолжетімді.", "warning")
        return redirect(url_for("profile"))
    cert = db.execute("SELECT * FROM certificates WHERE user_id=? AND event_id=?",
                      (user["id"], event_id)).fetchone()
    if not cert:
        cert_no = "VH-" + secrets.token_hex(4).upper()
        db.execute("INSERT INTO certificates(cert_no,user_id,event_id) VALUES(?,?,?)",
                   (cert_no, user["id"], event_id))
        db.commit()
    else:
        cert_no = cert["cert_no"]
    try:
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.pdfgen import canvas
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.pdfbase import pdfmetrics
        from reportlab.lib import colors
        from reportlab.lib.units import mm

        buffer = io.BytesIO()
        pdf = canvas.Canvas(buffer, pagesize=landscape(A4))
        width, height = landscape(A4)
        font_name = "Helvetica"
        # Қазақ әріптері үшін DejaVuSans.ttf файлын жобаға қосуға болады.
        font_path = os.path.join(BASE_DIR, "DejaVuSans.ttf")
        if os.path.exists(font_path):
            pdfmetrics.registerFont(TTFont("DejaVu", font_path))
            font_name = "DejaVu"
        pdf.setStrokeColor(colors.HexColor("#2563eb"))
        pdf.setLineWidth(4)
        pdf.rect(15*mm, 15*mm, width-30*mm, height-30*mm)
        pdf.setFont(font_name, 26)
        pdf.drawCentredString(width/2, height-55*mm, "ҚАТЫСУ СЕРТИФИКАТЫ")
        pdf.setFont(font_name, 16)
        pdf.drawCentredString(width/2, height-82*mm, user["name"])
        pdf.setFont(font_name, 12)
        pdf.drawCentredString(width/2, height-100*mm, f"«{member['title']}» іс-шарасына қатысқаны үшін")
        pdf.drawCentredString(width/2, height-115*mm, f"Күні: {member['event_date']} | Сағат: {member['hours_value']}")
        pdf.drawCentredString(width/2, 35*mm, f"Сертификат нөмірі: {cert_no}")
        pdf.save()
        buffer.seek(0)
        return send_file(buffer, as_attachment=True, download_name=f"{cert_no}.pdf",
                         mimetype="application/pdf")
    except ImportError:
        flash("PDF модульдері орнатылмаған. requirements.txt файлын қолданыңыз.", "warning")
        return redirect(url_for("profile"))


@app.route("/verify/<cert_no>")
def verify_certificate(cert_no):
    cert = get_db().execute("""
      SELECT c.cert_no,c.issued_at,u.name,e.title,e.event_date,e.hours_value
      FROM certificates c JOIN users u ON u.id=c.user_id
      JOIN events e ON e.id=c.event_id WHERE c.cert_no=?
    """, (cert_no,)).fetchone()
    if not cert:
        return page("Сертификат", "<div class='card'><h2>Сертификат табылмады</h2></div>"), 404
    return page("Сертификатты тексеру", f"""
      <div class="card"><h2>Сертификат расталды</h2>
      <p>Нөмірі: <b>{cert['cert_no']}</b></p><p>Ерікті: {cert['name']}</p>
      <p>Іс-шара: {cert['title']}</p><p>Күні: {cert['event_date']}</p>
      <p>Сағат: {cert['hours_value']}</p></div>""")


@app.route("/stats")
def stats():
    db = get_db()
    users = db.execute("SELECT COUNT(*) n FROM users WHERE role='user'").fetchone()["n"]
    events = db.execute("SELECT COUNT(*) n FROM events").fetchone()["n"]
    joins = db.execute("SELECT COUNT(*) n FROM event_members").fetchone()["n"]
    attended = db.execute("SELECT COUNT(*) n FROM event_members WHERE attended=1").fetchone()["n"]
    orgs = db.execute("SELECT COUNT(*) n FROM organizations").fetchone()["n"]
    return page("Статистика", f"""
      <h2>Портал статистикасы</h2><div class="grid">
      <div class="card"><div class="stat">{users}</div>Ерікті</div>
      <div class="card"><div class="stat">{events}</div>Іс-шара</div>
      <div class="card"><div class="stat">{joins}</div>Тіркелу</div>
      <div class="card"><div class="stat">{attended}</div>Расталған қатысу</div>
      <div class="card"><div class="stat">{orgs}</div>Ұйым</div></div>
      <div class="card"><h3>Қатысу көрсеткіші</h3>
      <div style="background:#e5e7eb;border-radius:10px;height:18px;overflow:hidden">
      <div style="height:18px;width:{(attended/joins*100 if joins else 0):.1f}%;background:#16845b"></div></div>
      <p>{(attended/joins*100 if joins else 0):.1f}% тіркелудің қатысуы расталған.</p></div>""")


@app.route("/admin")
@admin_required
def admin():
    db = get_db()
    members = db.execute("""
      SELECT m.event_id,m.user_id,m.attended,u.name,u.email,e.title,e.event_date
      FROM event_members m JOIN users u ON u.id=m.user_id
      JOIN events e ON e.id=m.event_id ORDER BY e.event_date DESC
    """).fetchall()
    member_rows = "".join(
        f"""<tr><td>{m['name']}<br><small>{m['email']}</small></td><td>{m['title']}</td>
        <td>{m['event_date']}</td><td>{'Расталған' if m['attended'] else 'Күтілуде'}</td>
        <td><form method="post" action="{url_for('mark_attendance',event_id=m['event_id'],user_id=m['user_id'])}">
        <button class="{'secondary' if m['attended'] else 'green'}">{'Қайтару' if m['attended'] else 'Қатысты деп белгілеу'}</button></form></td></tr>"""
        for m in members
    ) or "<tr><td colspan='5'>Тіркелгендер жоқ.</td></tr>"
    shares = db.execute("SELECT * FROM share_posts WHERE status='Күту' ORDER BY id").fetchall()
    share_rows = "".join(
        f"""<tr><td>{s['item_name']}</td><td>{s['author']} · {s['phone']}</td><td>{s['place']}</td>
        <td><form method="post" action="{url_for('approve_share',post_id=s['id'])}"><button class="green">Жариялау</button></form></td></tr>"""
        for s in shares
    ) or "<tr><td colspan='4'>Тексерілетін ұсыныс жоқ.</td></tr>"
    return page("Әкімші панелі", f"""
      <h2>Әкімші панелі</h2>
      <div class="card"><h3>Іс-шараға қатысуды растау</h3>
      <table><tr><th>Ерікті</th><th>Іс-шара</th><th>Күні</th><th>Мәртебе</th><th>Әрекет</th></tr>{member_rows}</table></div>
      <div class="card"><h3>Заттар ұсынысын тексеру</h3>
      <table><tr><th>Зат</th><th>Байланыс</th><th>Орны</th><th>Әрекет</th></tr>{share_rows}</table></div>""")


@app.route("/admin/attendance/<int:event_id>/<int:user_id>", methods=["POST"])
@admin_required
def mark_attendance(event_id, user_id):
    db = get_db()
    row = db.execute("SELECT attended FROM event_members WHERE event_id=? AND user_id=?",
                     (event_id, user_id)).fetchone()
    if row:
        db.execute("UPDATE event_members SET attended=? WHERE event_id=? AND user_id=?",
                   (0 if row["attended"] else 1, event_id, user_id))
        db.commit()
        flash("Қатысу мәртебесі жаңартылды.", "success")
    return redirect(url_for("admin"))


@app.route("/admin/share/<int:post_id>/approve", methods=["POST"])
@admin_required
def approve_share(post_id):
    get_db().execute("UPDATE share_posts SET status='Жарияланды' WHERE id=?", (post_id,))
    get_db().commit()
    flash("Ұсыныс жарияланды.", "success")
    return redirect(url_for("admin"))


@app.errorhandler(403)
def forbidden(_error):
    return page("Рұқсат жоқ", "<div class='card'><h2>Бұл бөлімге кіруге рұқсатыңыз жоқ.</h2></div>"), 403


@app.errorhandler(404)
def not_found(_error):
    return page("Табылмады", "<div class='card'><h2>Бет табылмады.</h2></div>"), 404


init_db()

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
    )
from urllib.parse import quote

import qrcode
from flask import (
    Flask, g, request, redirect, url_for, session, flash,
    render_template_string, abort, send_file
)
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "volunteer_hub.db"))
SECRET_KEY = os.environ.get("SECRET_KEY", "change-this-secret-key-before-production")
CONTACT_PHONE = os.environ.get("CONTACT_PHONE", "+7 747 055 30 07")

app = Flask(__name__)
app.config.update(SECRET_KEY=SECRET_KEY, MAX_CONTENT_LENGTH=4 * 1024 * 1024)


def esc(value):
    return html.escape(str(value or ""), quote=True)


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH, timeout=20)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
        g.db.execute("PRAGMA busy_timeout=20000")
    return g.db


@app.teardown_appcontext
def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def columns(db, table):
    return {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}


def add_column(db, table, column, definition):
    if column not in columns(db, table):
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db():
    db = sqlite3.connect(DB_PATH, timeout=20)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users(
      id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
      email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
      phone TEXT DEFAULT '', role TEXT NOT NULL DEFAULT 'user',
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS organizations(
      id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
      description TEXT DEFAULT '', address TEXT DEFAULT '',
      phone TEXT DEFAULT '', volunteer_count INTEGER DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS events(
      id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
      description TEXT DEFAULT '', place TEXT DEFAULT '',
      event_date TEXT NOT NULL, capacity INTEGER NOT NULL DEFAULT 20,
      hours_value REAL NOT NULL DEFAULT 2, created_by INTEGER,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      FOREIGN KEY(created_by) REFERENCES users(id)
    );
    CREATE TABLE IF NOT EXISTS event_members(
      id INTEGER PRIMARY KEY AUTOINCREMENT, event_id INTEGER NOT NULL,
      user_id INTEGER NOT NULL, attended INTEGER NOT NULL DEFAULT 0,
      UNIQUE(event_id,user_id),
      FOREIGN KEY(event_id) REFERENCES events(id) ON DELETE CASCADE,
      FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS animal_posts(
      id INTEGER PRIMARY KEY AUTOINCREMENT, author TEXT NOT NULL,
      phone TEXT NOT NULL, post_type TEXT NOT NULL, title TEXT NOT NULL,
      description TEXT NOT NULL, place TEXT DEFAULT '',
      status TEXT NOT NULL DEFAULT 'Белсенді',
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS help_requests(
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
      author TEXT NOT NULL, phone TEXT NOT NULL, title TEXT NOT NULL,
      description TEXT NOT NULL, place TEXT DEFAULT '',
      status TEXT NOT NULL DEFAULT 'Қаралуда',
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE SET NULL
    );
    CREATE TABLE IF NOT EXISTS share_posts(
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
      author TEXT NOT NULL, phone TEXT NOT NULL, item_name TEXT NOT NULL,
      description TEXT NOT NULL, place TEXT DEFAULT '',
      status TEXT NOT NULL DEFAULT 'Күту',
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE SET NULL
    );
    CREATE TABLE IF NOT EXISTS certificates(
      id INTEGER PRIMARY KEY AUTOINCREMENT, cert_no TEXT NOT NULL UNIQUE,
      user_id INTEGER NOT NULL, event_id INTEGER NOT NULL,
      issued_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      UNIQUE(user_id,event_id),
      FOREIGN KEY(user_id) REFERENCES users(id),
      FOREIGN KEY(event_id) REFERENCES events(id)
    );
    CREATE TABLE IF NOT EXISTS volunteer_requests(
      id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
      phone TEXT NOT NULL, email TEXT DEFAULT '', interest TEXT DEFAULT '',
      status TEXT NOT NULL DEFAULT 'Күту',
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS notifications(
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
      message TEXT NOT NULL, is_read INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    """)

    # Safe additions for databases created by earlier versions.
    add_column(db, "users", "phone", "TEXT DEFAULT ''")
    add_column(db, "users", "role", "TEXT NOT NULL DEFAULT 'user'")
    add_column(db, "organizations", "phone", "TEXT DEFAULT ''")
    add_column(db, "organizations", "volunteer_count", "INTEGER DEFAULT 0")
    add_column(db, "events", "description", "TEXT DEFAULT ''")
    add_column(db, "events", "place", "TEXT DEFAULT ''")
    add_column(db, "events", "capacity", "INTEGER NOT NULL DEFAULT 20")
    add_column(db, "events", "hours_value", "REAL NOT NULL DEFAULT 2")
    add_column(db, "events", "created_by", "INTEGER")
    add_column(db, "events", "is_active", "INTEGER NOT NULL DEFAULT 1")
    add_column(db, "event_members", "attended", "INTEGER NOT NULL DEFAULT 0")
    add_column(db, "certificates", "issued_at", "TEXT")
    db.execute("UPDATE certificates SET issued_at=CURRENT_TIMESTAMP WHERE issued_at IS NULL OR issued_at=''")

    admin_email = os.environ.get("ADMIN_EMAIL", "admin@volunteer.kz").lower()
    admin_password = os.environ.get("ADMIN_PASSWORD", "ChangeMe123!")
    if not db.execute("SELECT id FROM users WHERE email=?", (admin_email,)).fetchone():
        db.execute(
            "INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,?)",
            ("Volunteer Hub әкімшісі", admin_email,
             generate_password_hash(admin_password), "admin")
        )

    organizations = [
        ("«Волонтеры Кызылорды» қоғамдық қоры",
         "Әлеуметтік көмек, қайырымдылық және қоғамдық жобалар.",
         "Қызылорда қаласы, С. Төлыбеков көшесі, 2Б",
         "Байланыс нөмірін ұйымнан нақтылау қажет", 120),
        ("Облыстық волонтерлер фронт-офисі",
         "Волонтерлік бастамаларды үйлестіру және еріктілерге қолдау.",
         "Қызылорда қаласы, Сол жағалау, 15А",
         "Байланыс нөмірін нақтылау қажет", 150),
        ("Жастар ресурстық орталығы",
         "Жастар бастамалары және қоғамдық акциялар.",
         "Қызылорда қаласы", "Байланыс нөмірін нақтылау қажет", 85),
        ("Қызылорда қалалық жастар ұйымы",
         "Қоғамдық іс-шаралар мен жастар жобалары.",
         "Қызылорда қаласы", "Байланыс нөмірін нақтылау қажет", 70),
        ("«Бесарық» еріктілер тобы",
         "Ауыл тұрғындарына көмек және ауылды дамыту.",
         "Қызылорда облысы, Сырдария ауданы, Бесарық ауылы",
         "Байланыс нөмірін нақтылау қажет", 45),
        ("Жануарларды қорғау еріктілері",
         "Жануарларға қамқорлық және ақпарат тарату.",
         "Қызылорда қаласы", "Байланыс нөмірін нақтылау қажет", 35)
    ]
    for org in organizations:
        db.execute("""INSERT OR IGNORE INTO organizations
          (name,description,address,phone,volunteer_count) VALUES(?,?,?,?,?)""", org)

    samples = [
      ("Жан-жануарларға көмек","Жануарларға азық жеткізу және қамқорлық.","Қызылорда қаласы","2026-12-08",30,3),
      ("Таза Қызылорда","Қоғамдық аумақты тазарту акциясы.","Қызылорда қаласы","2026-12-10",40,3),
      ("Қарттарға қамқорлық","Қарт адамдарға қолдау көрсету.","Қызылорда қаласы","2026-12-12",20,2),
      ("Мейірімділік керуені","Киім-кешек пен қажетті заттарды жинау.","Қызылорда қаласы","2026-12-14",35,3),
      ("Балаларға біліммен көмек","Балаларға сабақ оқуға көмектесу.","Қызылорда қаласы","2026-12-16",25,2),
      ("Бесарық жастары","Ауыл аумағын абаттандыру.","Бесарық ауылы","2026-12-18",50,4),
      ("Жасыл аула","Аула мен жасыл желекті күту.","Қызылорда қаласы","2026-12-20",25,2),
      ("Қайырымдылық жәрмеңкесі","Қолдануға жарамды заттарды сұрыптау.","Қызылорда қаласы","2026-12-22",30,3),
      ("Сырдария жағалауын тазарту","Экологиялық тазалық акциясы.","Сырдария жағалауы","2026-12-26",35,3),
      ("Жақсылық эстафетасы","Қоғамға пайдалы бастамалар.","Қызылорда қаласы","2026-12-29",40,2)
    ]
    for item in samples:
        db.execute("""INSERT INTO events(title,description,place,event_date,capacity,hours_value)
          SELECT ?,?,?,?,?,? WHERE NOT EXISTS(SELECT 1 FROM events WHERE title=?)""",
          item + (item[0],))
    db.commit()
    db.close()


def current_user():
    uid = session.get("user_id")
    return get_db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone() if uid else None


def notify(user_id, message):
    get_db().execute("INSERT INTO notifications(user_id,message) VALUES(?,?)",
                     (user_id, message))


def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not current_user():
            flash("Бұл бөлімге кіру үшін жүйеге кіріңіз.", "warning")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapped


def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user or user["role"] != "admin":
            abort(403)
        return fn(*args, **kwargs)
    return wrapped


BASE = r"""
<!doctype html><html lang="kk"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }} — Volunteer Hub</title>
<style>
:root{--navy:#17324d;--blue:#2563eb;--light:#f3f6fb;--green:#16845b}
*{box-sizing:border-box}body{margin:0;font-family:Arial,sans-serif;background:var(--light);color:#1d2939}
header{background:var(--navy);color:white;padding:16px 4%;display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
header a{color:white;text-decoration:none;margin:0 6px;font-size:14px}.brand{font-weight:800;font-size:20px}nav{display:flex;flex-wrap:wrap;gap:5px}
main{max-width:1120px;margin:24px auto;padding:0 16px;min-height:70vh}
.hero{background:linear-gradient(120deg,#17324d,#2563eb);color:white;padding:30px;border-radius:18px;margin-bottom:18px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px}
.card{background:white;padding:18px;border-radius:14px;box-shadow:0 3px 14px #172b4d12;margin-bottom:14px}
.card h3{margin-top:0;color:var(--navy)}.muted{color:#667085;font-size:14px}
.btn,button{display:inline-block;background:var(--blue);color:white;border:0;border-radius:9px;padding:10px 14px;text-decoration:none;cursor:pointer}
.green{background:var(--green)}.secondary{background:#475467}.stat{font-size:28px;font-weight:bold;color:var(--blue)}
input,textarea,select{width:100%;padding:11px;border:1px solid #d0d5dd;border-radius:8px;margin:6px 0 13px;font:inherit}
textarea{min-height:90px}label{font-weight:600;font-size:14px}.flash{padding:12px;border-radius:8px;background:#e0edff;margin:10px 0}
table{width:100%;border-collapse:collapse;background:white}td,th{padding:9px;border-bottom:1px solid #eaecf0;text-align:left}
.badge{display:inline-block;padding:4px 8px;border-radius:20px;background:#e7f0ff;font-size:12px}
.bar{height:14px;background:#e5e7eb;border-radius:10px;overflow:hidden}.bar span{display:block;height:100%;background:#16845b}
footer{text-align:center;padding:24px;color:#667085}
#vh-bot-toggle{position:fixed;right:18px;bottom:18px;z-index:99;border-radius:50px;background:#17324d}
#vh-bot-panel{display:none;position:fixed;right:18px;bottom:78px;width:min(360px,calc(100vw - 36px));max-height:72vh;overflow:auto;z-index:99;background:white;border:1px solid #ddd;border-radius:16px;padding:16px;box-shadow:0 8px 30px #0003}
#vh-bot-answer{display:none;background:#f3f6fb;padding:12px;border-radius:10px;white-space:pre-wrap}
@media(max-width:600px){header{display:block}nav{margin-top:12px}.hero{padding:22px}td,th{font-size:12px;padding:6px}}
</style></head><body>
<header><a class="brand" href="{{ url_for('index') }}">Volunteer Hub</a><nav>
<a href="{{ url_for('events') }}">Іс-шаралар</a><a href="{{ url_for('organizations') }}">Ұйымдар</a>
<a href="{{ url_for('animals') }}">Жануарларға көмек</a><a href="{{ url_for('help_posts') }}">Көмек сұрау</a>
<a href="{{ url_for('share_posts') }}">Заттар беру</a><a href="{{ url_for('volunteer_signup') }}">Волонтер болу</a>
<a href="{{ url_for('stats') }}">Статистика</a>
{% if user %}<a href="{{ url_for('profile') }}">Профиль</a>
{% if user.role=='admin' %}<a href="{{ url_for('admin') }}">Әкімші</a>{% endif %}
<a href="{{ url_for('logout') }}">Шығу</a>{% else %}
<a href="{{ url_for('login') }}">Кіру</a><a href="{{ url_for('register') }}">Тіркелу</a>{% endif %}
</nav></header><main>
{% with messages=get_flashed_messages(with_categories=true) %}{% for category,message in messages %}<div class="flash">{{ message }}</div>{% endfor %}{% endwith %}
{{ content|safe }}</main>
<footer>Volunteer Hub · Қызылорда волонтерлер порталы<br>Байланыс: {{ contact_phone }}</footer>
<button id="vh-bot-toggle" type="button">💬 Көмекші</button>
<section id="vh-bot-panel"><button id="vh-bot-close" class="secondary" type="button">Жабу</button>
<h3>Volunteer Hub көмекшісі</h3><p class="muted">30 сұрақтың бірін таңдаңыз.</p>
<select id="vh-bot-question"><option value="">Сұрақты таңдаңыз</option></select><div id="vh-bot-answer"></div></section>
<script>
(function(){
const qa=[
["Volunteer Hub деген не?","Қызылордадағы волонтерлік ұйымдар мен іс-шаралар порталы."],
["Қалай волонтер боламын?","«Волонтер болу» бөліміне телефон арқылы өтінім қалдырыңыз."],
["Қалай тіркелемін?","«Тіркелу» бөлімінде аты-жөніңіз, email және құпиясөзді енгізіңіз."],
["Жүйеге қалай кіремін?","Тіркелген email мен құпиясөзді қолданыңыз."],
["Құпиясөзді ұмытсам ше?","Әкімшіге хабарласып, құпиясөзді қалпына келтіруді сұраңыз."],
["Іс-шараларды қайдан көремін?","Мәзірдегі «Іс-шаралар» бөлімінен."],
["Іс-шараға қалай тіркелемін?","Жүйеге кіріп, іс-шарадағы «Қатысу» батырмасын басыңыз."],
["Орын қалмаса ше?","Орын саны толғанда тіркелу жабылады."],
["Екі рет тіркеле аламын ба?","Жоқ, бір аккаунт бір рет тіркеледі."],
["Іс-шара ұсына аламын ба?","Іс-шаралар бетіндегі ұсыныс формасын толтырыңыз."],
["Қатысуды кім растайды?","Әкімші қатысуды растайды."],
["Сертификатты қалай аламын?","Қатысу расталған соң профильден PDF жүктеңіз."],
["Сертификат қайда?","Профильдегі іс-шаралар кестесінде."],
["QR код не үшін керек?","Сертификаттың түпнұсқалығын тексеру үшін."],
["Волонтерлік сағат қалай есептеледі?","Әкімші қатысуды растағаннан кейін есептеледі."],
["Ұйымдар қайда?","Мәзірдегі «Ұйымдар» бөлімінде."],
["Ұйымға қалай хабарласамын?","Карточкадағы байланыс ақпаратын қараңыз."],
["Жануарларға көмек қалай беремін?","Жануарларға көмек бөлімінде хабарландыру қалдырыңыз."],
["Жануар туралы хабарландыру қалай беремін?","Форманы толтырып, жариялау батырмасын басыңыз."],
["Жоғалған жануар туралы жаза аламын ба?","Иә, хабарландыру түрін таңдаңыз."],
["Табылған жануар туралы жаза аламын ба?","Иә, табылған жерін және сипаттамасын енгізіңіз."],
["Көмек сұрауын қалай беремін?","Көмек сұрау бөлімінде форма толтырыңыз."],
["Көмек сұрауын кім көреді?","Жарияланған сұраулар осы бөлімде көрсетіледі."],
["Қандай зат ұсынуға болады?","Жарамды киім, аяқкиім, кітап және тұрмыстық заттар."],
["Затты қалай ұсынамын?","Заттар беру бөліміндегі форманы толтырыңыз."],
["Неге зат бірден көрінбейді?","Әкімші тексеріп, жариялағаннан кейін көрінеді."],
["Статистиканы қайдан көремін?","Статистика бөлімінен."],
["Профильде не бар?","Жеке мәліметтер, сағаттар және тіркелген іс-шаралар."],
["Әкімші панеліне кім кіреді?","Тек әкімші рөлі бар аккаунт."],
["Қауіпсіздікті қалай сақтаймын?","Құпиясөзді бермеңіз. Кездесуді қоғамдық жерде, сенімді ересекпен ұйымдастырыңыз."]
];
const t=document.getElementById("vh-bot-toggle"),p=document.getElementById("vh-bot-panel"),
c=document.getElementById("vh-bot-close"),s=document.getElementById("vh-bot-question"),
a=document.getElementById("vh-bot-answer");
qa.forEach((x,i)=>{let o=document.createElement("option");o.value=i;o.textContent=(i+1)+". "+x[0];s.appendChild(o)});
t.onclick=()=>p.style.display=p.style.display==="block"?"none":"block";
c.onclick=()=>p.style.display="none";
s.onchange=()=>{a.style.display=s.value===""?"none":"block";a.textContent=s.value===""?"":qa[Number(s.value)][1]};
})();
</script></body></html>
"""


def page(title, content):
    return render_template_string(BASE, title=title, content=content,
                                  user=current_user(), contact_phone=CONTACT_PHONE)


@app.route("/")
def index():
    db = get_db()
    ev = db.execute("SELECT COUNT(*) n FROM events WHERE is_active=1").fetchone()["n"]
    org = db.execute("SELECT COUNT(*) n FROM organizations").fetchone()["n"]
    vol = db.execute("SELECT COUNT(*) n FROM users WHERE role='user'").fetchone()["n"]
    return page("Басты бет", f"""
    <section class="hero"><h1>Жақсылық бірге жасалады!</h1>
    <p>Volunteer Hub — Қызылорда қаласы мен облысындағы волонтерлік ұйымдар,
    іс-шаралар және көмек бастамаларын біріктіретін портал.</p>
    <a class="btn green" href="{url_for('events')}">Іс-шараларды көру</a>
    <a class="btn secondary" href="{url_for('volunteer_signup')}">Ерікті болу</a></section>
    <div class="grid"><div class="card"><div class="stat">{ev}</div>Белсенді іс-шара</div>
    <div class="card"><div class="stat">{org}</div>Ұйым</div>
    <div class="card"><div class="stat">{vol}</div>Тіркелген ерікті</div></div>
    <div class="grid">
    <div class="card"><h3>🐾 Жануарларға көмек</h3><a class="btn" href="{url_for('animals')}">Ашу</a></div>
    <div class="card"><h3>🤝 Көмек сұрау</h3><a class="btn" href="{url_for('help_posts')}">Ашу</a></div>
    <div class="card"><h3>🎁 Заттар беру</h3><a class="btn" href="{url_for('share_posts')}">Ашу</a></div></div>""")


@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        name=request.form.get("name","").strip()
        email=request.form.get("email","").strip().lower()
        phone=request.form.get("phone","").strip()
        password=request.form.get("password","")
        if not name or not email or len(password)<6:
            flash("Аты-жөніңізді, email және кемінде 6 таңбалы құпиясөзді енгізіңіз.")
        else:
            try:
                get_db().execute("INSERT INTO users(name,email,password_hash,phone) VALUES(?,?,?,?)",
                  (name,email,generate_password_hash(password),phone))
                get_db().commit()
                flash("Тіркелу сәтті аяқталды.")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("Бұл email бұрын тіркелген.")
    return page("Тіркелу", """<div class="card"><h2>Ерікті ретінде тіркелу</h2><form method="post">
    <label>Аты-жөні</label><input name="name" required><label>Email</label><input type="email" name="email" required>
    <label>Телефон</label><input name="phone"><label>Құпиясөз (кемінде 6 таңба)</label>
    <input type="password" name="password" minlength="6" required><button>Тіркелу</button></form></div>""")


@app.route("/volunteer", methods=["GET","POST"])
def volunteer_signup():
    if request.method=="POST":
        name=request.form.get("name","").strip()
        phone=request.form.get("phone","").strip()
        email=request.form.get("email","").strip()
        interest=request.form.get("interest","").strip()
        if not name or not phone:
            flash("Аты-жөніңіз бен телефон нөміріңіз міндетті.")
        else:
            get_db().execute("INSERT INTO volunteer_requests(name,phone,email,interest) VALUES(?,?,?,?)",
                             (name,phone,email,interest))
            get_db().commit()
            flash("Өтінім қабылданды. Ұйымдастырушы хабарласады.")
            return redirect(url_for("volunteer_signup"))
    return page("Волонтер болу", """<div class="card"><h2>Волонтер болуға өтінім</h2>
    <p>Сайтқа тіркелмей-ақ өтінім қалдыра аласыз.</p><form method="post">
    <label>Аты-жөні</label><input name="name" required><label>Телефон</label><input name="phone" required>
    <label>Email (міндетті емес)</label><input type="email" name="email">
    <label>Қызығушылығыңыз</label><textarea name="interest"></textarea><button>Өтінім жіберу</button></form></div>""")


@app.route("/login",methods=["GET","POST"])
def login():
    if request.method=="POST":
        email=request.form.get("email","").strip().lower()
        user=get_db().execute("SELECT * FROM users WHERE email=?",(email,)).fetchone()
        if user and check_password_hash(user["password_hash"],request.form.get("password","")):
            session.clear();session["user_id"]=user["id"]
            flash("Жүйеге сәтті кірдіңіз.");return redirect(url_for("index"))
        flash("Email немесе құпиясөз қате.")
    return page("Кіру","""<div class="card"><h2>Жүйеге кіру</h2><form method="post">
    <label>Email</label><input type="email" name="email" required><label>Құпиясөз</label>
    <input type="password" name="password" required><button>Кіру</button></form></div>""")


@app.route("/logout")
def logout():
    session.clear();flash("Жүйеден шықтыңыз.");return redirect(url_for("index"))


@app.route("/organizations")
def organizations():
    rows=get_db().execute("SELECT * FROM organizations ORDER BY name").fetchall()
    cards="".join(f"""<div class="card"><h3>{esc(r['name'])}</h3><p>{esc(r['description'])}</p>
    <p>📍 {esc(r['address'])}</p><p>☎ {esc(r['phone'])}</p>
    <span class="badge">Еріктілер саны: {int(r['volunteer_count'] or 0)} (шамамен)</span></div>""" for r in rows)
    return page("Ұйымдар","<h2>Волонтерлік ұйымдар</h2><div class='grid'>"+cards+"</div>")


@app.route("/events",methods=["GET","POST"])
def events():
    db=get_db();user=current_user()
    if request.method=="POST":
        if not user: return redirect(url_for("login"))
        title=request.form.get("title","").strip()
        desc=request.form.get("description","").strip()
        place=request.form.get("place","").strip()
        date=request.form.get("event_date","").strip()
        try:
            cap=int(request.form.get("capacity","0"));hours=float(request.form.get("hours_value","2"))
            datetime.strptime(date,"%Y-%m-%d")
            if not title or cap<1 or hours<0: raise ValueError
            db.execute("INSERT INTO events(title,description,place,event_date,capacity,hours_value,created_by) VALUES(?,?,?,?,?,?,?)",
                       (title,desc,place,date,cap,hours,user["id"]))
            db.commit();flash("Іс-шара ұсынысы қосылды.");return redirect(url_for("events"))
        except (ValueError,TypeError): flash("Мәліметтерді дұрыс толтырыңыз.")
    rows=db.execute("""SELECT e.*,
      (SELECT COUNT(*) FROM event_members m WHERE m.event_id=e.id) joined,
      (SELECT COUNT(*) FROM event_members m WHERE m.event_id=e.id AND m.user_id=?) is_joined
      FROM events e WHERE e.is_active=1 ORDER BY e.event_date,e.id""",
      (user["id"] if user else -1,)).fetchall()
    cards=""
    for e in rows:
        full=e["joined"]>=e["capacity"]
        if user and e["is_joined"]: action="<span class='badge'>Сіз тіркелгенсіз</span>"
        elif user and not full: action=f"<form method='post' action='{url_for('join_event',event_id=e['id'])}'><button>Қатысу</button></form>"
        elif full: action="<span class='badge'>Орын жоқ</span>"
        else: action=f"<a class='btn' href='{url_for('login')}'>Кіру</a>"
        cards+=f"""<div class="card"><h3>{esc(e['title'])}</h3><p>{esc(e['description'])}</p>
        <p>📅 {esc(e['event_date'])} · 📍 {esc(e['place'])}</p>
        <p>Бос орын: {max(0,e['capacity']-e['joined'])} / {e['capacity']} · Сағат: {e['hours_value']}</p>{action}</div>"""
    form=""
    if user:
        form="""<div class="card"><h3>Жаңа іс-шара ұсыну</h3><form method="post">
        <label>Атауы</label><input name="title" required><label>Сипаттамасы</label><textarea name="description"></textarea>
        <label>Өтетін орны</label><input name="place" required><label>Күні</label><input type="date" name="event_date" required>
        <label>Қатысушы саны</label><input type="number" name="capacity" min="1" value="20" required>
        <label>Волонтерлік сағат</label><input type="number" name="hours_value" min="0" step=".5" value="2">
        <button>Ұсыну</button></form></div>"""
    return page("Іс-шаралар","<h2>Волонтерлік іс-шаралар</h2>"+form+"<div class='grid'>"+cards+"</div>")


@app.route("/event/<int:event_id>/join",methods=["POST"])
@login_required
def join_event(event_id):
    db=get_db();user=current_user()
    try:
        db.execute("BEGIN IMMEDIATE")
        event=db.execute("SELECT * FROM events WHERE id=? AND is_active=1",(event_id,)).fetchone()
        if not event: abort(404)
        count=db.execute("SELECT COUNT(*) n FROM event_members WHERE event_id=?",(event_id,)).fetchone()["n"]
        if count>=event["capacity"]:
            db.rollback();flash("Бос орын қалмады.")
        else:
            db.execute("INSERT INTO event_members(event_id,user_id) VALUES(?,?)",(event_id,user["id"]))
            notify(user["id"],f"«{event['title']}» іс-шарасына тіркелдіңіз.")
            db.commit();flash("Іс-шараға тіркелдіңіз.")
    except sqlite3.IntegrityError:
        db.rollback();flash("Сіз бұл іс-шараға бұрын тіркелгенсіз.")
    return redirect(url_for("events"))


@app.route("/animals",methods=["GET","POST"])
def animals():
    db=get_db()
    if request.method=="POST":
        vals=[request.form.get(k,"").strip() for k in ("author","phone","post_type","title","description","place")]
        if not all(vals[:5]): flash("Міндетті жолдарды толтырыңыз.")
        else:
            db.execute("INSERT INTO animal_posts(author,phone,post_type,title,description,place) VALUES(?,?,?,?,?,?)",vals)
            db.commit();flash("Хабарландыру жарияланды.");return redirect(url_for("animals"))
    rows=db.execute("SELECT * FROM animal_posts WHERE status='Белсенді' ORDER BY id DESC").fetchall()
    cards="".join(f"""<div class="card"><span class="badge">{esc(r['post_type'])}</span><h3>{esc(r['title'])}</h3>
    <p>{esc(r['description'])}</p><p>📍 {esc(r['place'])}</p><p>{esc(r['author'])} · {esc(r['phone'])}</p></div>""" for r in rows)
    form="""<div class="card"><h3>Жануар туралы хабарландыру</h3><form method="post">
    <label>Аты-жөніңіз</label><input name="author" required><label>Телефон</label><input name="phone" required>
    <label>Түрі</label><select name="post_type"><option>Көмек керек</option><option>Жоғалған жануар</option>
    <option>Табылған жануар</option><option>Үй жануарын асырап алу</option></select>
    <label>Тақырып</label><input name="title" required><label>Сипаттама</label><textarea name="description" required></textarea>
    <label>Орналасқан жері</label><input name="place"><button>Жариялау</button></form></div>"""
    return page("Жануарларға көмек","<h2>Жан-жануарларға көмек</h2>"+form+"<div class='grid'>"+(cards or "<div class='card'>Әзірге хабарландыру жоқ.</div>")+"</div>")


@app.route("/help",methods=["GET","POST"])
@login_required
def help_posts():
    db=get_db();u=current_user()
    if request.method=="POST":
        title=request.form.get("title","").strip();desc=request.form.get("description","").strip()
        phone=request.form.get("phone","").strip() or u["phone"];place=request.form.get("place","").strip()
        if title and desc and phone:
            db.execute("INSERT INTO help_requests(user_id,author,phone,title,description,place) VALUES(?,?,?,?,?,?)",
                       (u["id"],u["name"],phone,title,desc,place));db.commit();flash("Көмек сұрауы жарияланды.");return redirect(url_for("help_posts"))
        flash("Тақырып, сипаттама және телефон қажет.")
    rows=db.execute("SELECT * FROM help_requests WHERE status!='Жабылды' ORDER BY id DESC").fetchall()
    cards="".join(f"""<div class="card"><h3>{esc(r['title'])}</h3><p>{esc(r['description'])}</p>
    <p>{esc(r['place'])} · {esc(r['phone'])}</p><span class="badge">{esc(r['status'])}</span></div>""" for r in rows)
    form="""<div class="card"><h3>Көмек сұрауын жариялау</h3><form method="post"><label>Тақырып</label><input name="title" required>
    <label>Сипаттама</label><textarea name="description" required></textarea><label>Телефон</label><input name="phone">
    <label>Орналасқан жері</label><input name="place"><button>Жариялау</button></form></div>"""
    return page("Көмек сұрау","<h2>Көмек сұраулары</h2>"+form+"<div class='grid'>"+(cards or "<div class='card'>Әзірге сұрау жоқ.</div>")+"</div>")


@app.route("/share",methods=["GET","POST"])
@login_required
def share_posts():
    db=get_db();u=current_user()
    if request.method=="POST":
        item=request.form.get("item_name","").strip();desc=request.form.get("description","").strip()
        phone=request.form.get("phone","").strip() or u["phone"];place=request.form.get("place","").strip()
        if item and desc and phone:
            db.execute("INSERT INTO share_posts(user_id,author,phone,item_name,description,place) VALUES(?,?,?,?,?,?)",
                       (u["id"],u["name"],phone,item,desc,place));db.commit();flash("Ұсыныс әкімші тексеруіне жіберілді.");return redirect(url_for("share_posts"))
        flash("Зат атауы, сипаттамасы және телефон қажет.")
    rows=db.execute("SELECT * FROM share_posts WHERE status='Жарияланды' ORDER BY id DESC").fetchall()
    cards="".join(f"""<div class="card"><h3>{esc(r['item_name'])}</h3><p>{esc(r['description'])}</p>
    <p>{esc(r['place'])} · {esc(r['author'])} · {esc(r['phone'])}</p></div>""" for r in rows)
    form="""<div class="card"><h3>Зат ұсыну</h3><form method="post"><label>Зат атауы</label><input name="item_name" required>
    <label>Сипаттама</label><textarea name="description" required></textarea><label>Телефон</label><input name="phone">
    <label>Орналасқан жері</label><input name="place"><button>Ұсыну</button></form></div>"""
    return page("Заттар беру","<h2>Киім-кешек және заттар беру</h2>"+form+"<div class='grid'>"+(cards or "<div class='card'>Әзірге зат ұсынылмаған.</div>")+"</div>")


@app.route("/profile")
@login_required
def profile():
    u=current_user();db=get_db()
    joined=db.execute("""SELECT e.*,m.attended FROM event_members m JOIN events e ON e.id=m.event_id
      WHERE m.user_id=? ORDER BY e.event_date""",(u["id"],)).fetchall()
    hours=sum(float(r["hours_value"] or 0) for r in joined if r["attended"])
    items="".join(f"""<tr><td>{esc(r['title'])}</td><td>{esc(r['event_date'])}</td>
      <td>{'Расталған' if r['attended'] else 'Тіркелген'}</td><td>{f"<a href='{url_for('certificate_pdf',event_id=r['id'])}'>PDF сертификат</a>" if r['attended'] else 'Расталған соң беріледі'}</td></tr>""" for r in joined)
    notes=db.execute("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 20",(u["id"],)).fetchall()
    note_html="".join(f"<p>🔔 {esc(n['message'])} <small>{esc(n['created_at'])}</small></p>" for n in notes) or "<p>Хабарландыру жоқ.</p>"
    db.execute("UPDATE notifications SET is_read=1 WHERE user_id=?",(u["id"],));db.commit()
    return page("Профиль",f"""<div class="card"><h2>{esc(u['name'])}</h2><p>Email: {esc(u['email'])} · Телефон: {esc(u['phone'])}</p>
    <p>Расталған волонтерлік сағат: <b>{hours}</b></p></div>
    <div class="card"><h3>Хабарландырулар</h3>{note_html}</div>
    <div class="card"><h3>Менің іс-шараларым</h3><table><tr><th>Іс-шара</th><th>Күні</th><th>Мәртебе</th><th>Сертификат</th></tr>
    {items or "<tr><td colspan='4'>Әзірге тіркелу жоқ.</td></tr>"}</table></div>""")


@app.route("/certificate/<int:event_id>.pdf")
@login_required
def certificate_pdf(event_id):
    u=current_user();db=get_db()
    member=db.execute("""SELECT m.attended,e.title,e.event_date,e.hours_value FROM event_members m
      JOIN events e ON e.id=m.event_id WHERE m.event_id=? AND m.user_id=?""",(event_id,u["id"])).fetchone()
    if not member or not member["attended"]:
        flash("Қатысу әкімшімен расталғаннан кейін сертификат беріледі.");return redirect(url_for("profile"))
    cert=db.execute("SELECT * FROM certificates WHERE user_id=? AND event_id=?",(u["id"],event_id)).fetchone()
    if not cert:
        cert_no="VH-"+secrets.token_hex(4).upper()
        db.execute("INSERT INTO certificates(cert_no,user_id,event_id) VALUES(?,?,?)",(cert_no,u["id"],event_id));db.commit()
    else: cert_no=cert["cert_no"]
    try:
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.pdfgen import canvas
        from reportlab.lib import colors
        from reportlab.lib.units import mm
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        buffer=io.BytesIO();pdf=canvas.Canvas(buffer,pagesize=landscape(A4))
        width,height=landscape(A4);font="Helvetica"
        font_path=os.path.join(BASE_DIR,"DejaVuSans.ttf")
        if os.path.exists(font_path):
            pdfmetrics.registerFont(TTFont("DejaVu",font_path));font="DejaVu"
        pdf.setStrokeColor(colors.HexColor("#2563eb"));pdf.setLineWidth(4)
        pdf.rect(15*mm,15*mm,width-30*mm,height-30*mm)
        pdf.setFont(font,25);pdf.drawCentredString(width/2,height-52*mm,"ҚАТЫСУ СЕРТИФИКАТЫ")
        pdf.setFont(font,17);pdf.drawCentredString(width/2,height-78*mm,u["name"])
        pdf.setFont(font,12);pdf.drawCentredString(width/2,height-96*mm,f"«{member['title']}» іс-шарасына қатысқаны үшін")
        pdf.drawCentredString(width/2,height-110*mm,f"Күні: {member['event_date']} | Сағат: {member['hours_value']}")
        verify_url=url_for("verify_certificate",cert_no=cert_no,_external=True)
        qr=qrcode.make(verify_url);qr_buf=io.BytesIO();qr.save(qr_buf,format="PNG");qr_buf.seek(0)
        from reportlab.lib.utils import ImageReader
        pdf.drawImage(ImageReader(qr_buf),width-55*mm,22*mm,width=30*mm,height=30*mm)
        pdf.setFont(font,10);pdf.drawString(20*mm,25*mm,f"Сертификат № {cert_no}")
        pdf.save();buffer.seek(0)
        return send_file(buffer,as_attachment=True,download_name=f"{cert_no}.pdf",mimetype="application/pdf")
    except ImportError:
        flash("PDF модулі орнатылмаған. requirements.txt файлын тексеріңіз.");return redirect(url_for("profile"))


@app.route("/verify/<cert_no>")
def verify_certificate(cert_no):
    cert=get_db().execute("""SELECT c.cert_no,c.issued_at,u.name,e.title,e.event_date,e.hours_value
      FROM certificates c JOIN users u ON u.id=c.user_id JOIN events e ON e.id=c.event_id
      WHERE c.cert_no=?""",(cert_no,)).fetchone()
    if not cert: return page("Сертификат","<div class='card'><h2>Сертификат табылмады</h2></div>"),404
    return page("Сертификатты тексеру",f"""<div class="card"><h2>Сертификат расталды ✓</h2>
    <p>Нөмірі: <b>{esc(cert['cert_no'])}</b></p><p>Ерікті: {esc(cert['name'])}</p>
    <p>Іс-шара: {esc(cert['title'])}</p><p>Күні: {esc(cert['event_date'])}</p>
    <p>Сағат: {esc(cert['hours_value'])}</p></div>""")


@app.route("/stats")
def stats():
    db=get_db()
    users=db.execute("SELECT COUNT(*) n FROM users WHERE role='user'").fetchone()["n"]
    events=db.execute("SELECT COUNT(*) n FROM events WHERE is_active=1").fetchone()["n"]
    joins=db.execute("SELECT COUNT(*) n FROM event_members").fetchone()["n"]
    attended=db.execute("SELECT COUNT(*) n FROM event_members WHERE attended=1").fetchone()["n"]
    orgs=db.execute("SELECT COUNT(*) n FROM organizations").fetchone()["n"]
    monthly=db.execute("""SELECT substr(event_date,1,7) month,COUNT(*) total FROM events
      GROUP BY substr(event_date,1,7) ORDER BY month""").fetchall()
    maxv=max([r["total"] for r in monthly],default=1)
    chart="".join(f"<p>{esc(r['month'])} · {r['total']} іс-шара</p><div class='bar'><span style='width:{r['total']/maxv*100:.1f}%'></span></div>" for r in monthly)
    percent=attended/joins*100 if joins else 0
    return page("Статистика",f"""<h2>Портал статистикасы</h2><div class="grid">
    <div class="card"><div class="stat">{users}</div>Ерікті</div><div class="card"><div class="stat">{events}</div>Іс-шара</div>
    <div class="card"><div class="stat">{joins}</div>Тіркелу</div><div class="card"><div class="stat">{attended}</div>Расталған қатысу</div>
    <div class="card"><div class="stat">{orgs}</div>Ұйым</div></div>
    <div class="card"><h3>Қатысу көрсеткіші</h3><div class="bar"><span style="width:{percent:.1f}%"></span></div><p>{percent:.1f}%</p></div>
    <div class="card"><h3>Іс-шаралар графигі</h3>{chart or 'Дерек әзірге жоқ.'}</div>""")


@app.route("/admin")
@admin_required
def admin():
    db=get_db()
    members=db.execute("""SELECT m.event_id,m.user_id,m.attended,u.name,u.email,e.title,e.event_date
      FROM event_members m JOIN users u ON u.id=m.user_id JOIN events e ON e.id=m.event_id
      ORDER BY e.event_date DESC""").fetchall()
    member_rows="".join(f"""<tr><td>{esc(m['name'])}<br>{esc(m['email'])}</td><td>{esc(m['title'])}</td>
      <td>{esc(m['event_date'])}</td><td>{'Расталған' if m['attended'] else 'Күтілуде'}</td>
      <td><form method="post" action="{url_for('mark_attendance',event_id=m['event_id'],user_id=m['user_id'])}">
      <button>{'Қайтару' if m['attended'] else 'Қатысты деп белгілеу'}</button></form></td></tr>""" for m in members)
    shares=db.execute("SELECT * FROM share_posts WHERE status='Күту' ORDER BY id").fetchall()
    share_rows="".join(f"""<tr><td>{esc(s['item_name'])}</td><td>{esc(s['author'])} · {esc(s['phone'])}</td><td>{esc(s['place'])}</td>
      <td><form method="post" action="{url_for('approve_share',post_id=s['id'])}"><button>Жариялау</button></form></td></tr>""" for s in shares)
    # Қауіпсіздік үшін: бұрынғы деректер базасында кесте болмаса, осы жерде жасалады.
    db.execute("""CREATE TABLE IF NOT EXISTS volunteer_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        phone TEXT NOT NULL,
        email TEXT DEFAULT '',
        interest TEXT DEFAULT '',
        status TEXT NOT NULL DEFAULT 'Күту',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")
    db.commit()
    requests=db.execute("SELECT * FROM volunteer_requests WHERE status='Күту' ORDER BY id DESC").fetchall()
    req_rows="".join(f"<tr><td>{esc(r['name'])}</td><td>{esc(r['phone'])}</td><td>{esc(r['email'])}</td><td>{esc(r['interest'])}</td></tr>" for r in requests)
    events=db.execute("SELECT id,title,is_active FROM events ORDER BY id DESC").fetchall()
    event_rows="".join(f"""<tr><td>{esc(e['title'])}</td><td>{'Белсенді' if e['is_active'] else 'Жасырын'}</td>
      <td><form method="post" action="{url_for('toggle_event',event_id=e['id'])}"><button>Күйін ауыстыру</button></form></td></tr>""" for e in events)
    return page("Әкімші панелі",f"""<h2>Әкімші панелі</h2>
    <div class="card"><h3>Қатысуды растау</h3><table><tr><th>Ерікті</th><th>Іс-шара</th><th>Күні</th><th>Күйі</th><th>Әрекет</th></tr>
    {member_rows or '<tr><td colspan="5">Тіркелгендер жоқ.</td></tr>'}</table></div>
    <div class="card"><h3>Зат ұсыныстарын тексеру</h3><table><tr><th>Зат</th><th>Байланыс</th><th>Орны</th><th></th></tr>
    {share_rows or '<tr><td colspan="4">Ұсыныс жоқ.</td></tr>'}</table></div>
    <div class="card"><h3>Тіркелмей берілген волонтер өтінімдері</h3><table><tr><th>Аты</th><th>Телефон</th><th>Email</th><th>Қызығушылығы</th></tr>
    {req_rows or '<tr><td colspan="4">Өтінім жоқ.</td></tr>'}</table></div>
    <div class="card"><h3>Іс-шараларды басқару</h3><table><tr><th>Атауы</th><th>Күйі</th><th></th></tr>
    {event_rows}</table></div>""")


@app.route("/admin/attendance/<int:event_id>/<int:user_id>",methods=["POST"])
@admin_required
def mark_attendance(event_id,user_id):
    db=get_db()
    row=db.execute("SELECT attended FROM event_members WHERE event_id=? AND user_id=?",(event_id,user_id)).fetchone()
    if row:
        new_value=0 if row["attended"] else 1
        db.execute("UPDATE event_members SET attended=? WHERE event_id=? AND user_id=?",(new_value,event_id,user_id))
        notify(user_id,"Іс-шараға қатысуыңыз расталды." if new_value else "Қатысу мәртебесі өзгертілді.")
        db.commit();flash("Қатысу мәртебесі жаңартылды.")
    return redirect(url_for("admin"))


@app.route("/admin/share/<int:post_id>/approve",methods=["POST"])
@admin_required
def approve_share(post_id):
    get_db().execute("UPDATE share_posts SET status='Жарияланды' WHERE id=?",(post_id,))
    get_db().commit();flash("Ұсыныс жарияланды.");return redirect(url_for("admin"))


@app.route("/admin/event/<int:event_id>/toggle",methods=["POST"])
@admin_required
def toggle_event(event_id):
    db=get_db();row=db.execute("SELECT is_active FROM events WHERE id=?",(event_id,)).fetchone()
    if row:
        db.execute("UPDATE events SET is_active=? WHERE id=?",(0 if row["is_active"] else 1,event_id))
        db.commit();flash("Іс-шара күйі жаңартылды.")
    return redirect(url_for("admin"))


@app.errorhandler(403)
def forbidden(_e):
    return page("Рұқсат жоқ","<div class='card'><h2>Бұл бөлімге рұқсатыңыз жоқ.</h2></div>"),403


@app.errorhandler(404)
def not_found(_e):
    return page("Табылмады","<div class='card'><h2>Бет табылмады.</h2></div>"),404


init_db()

if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)),debug=False)
