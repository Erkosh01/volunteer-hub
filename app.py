import os
import io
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
SITE_PHONE = "87470553007"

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

    # Ескі деректерді сақтап, жаңа бағандарды қосу.
    add_column_if_missing(db, "events", "hours_value", "REAL NOT NULL DEFAULT 2")
    add_column_if_missing(db, "events", "is_active", "INTEGER NOT NULL DEFAULT 1")
    add_column_if_missing(db, "organizations", "is_active", "INTEGER NOT NULL DEFAULT 1")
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

    # Демонстрациялық ұйым деректері. Байланыс нөмірлері нақты ұйымдарға тиесілі емес.
    organizations = [
        ("«Волонтеры Кызылорды» қоғамдық қоры",
         "Әлеуметтік көмек, қайырымдылық және қоғамдық жобалар.",
         "Қызылорда қаласы, С. Төлыбеков көшесі, 2Б", "87000000001", 120),
        ("Облыстық волонтерлер фронт-офисі",
         "Волонтерлік бастамаларды үйлестіру және еріктілерге қолдау көрсету.",
         "Қызылорда қаласы, Сол жағалау, 15А", "87000000002", 150),
        ("Жастар ресурстық орталығы",
         "Жастар бастамалары, қоғамдық акциялар және еріктілер қозғалысы.",
         "Қызылорда қаласы", "87000000003", 85),
        ("Қызылорда қалалық жастар ұйымы",
         "Қоғамдық іс-шаралар мен жастар жобаларын ұйымдастыру.",
         "Қызылорда қаласы", "87000000004", 70),
        ("«Бесарық» еріктілер тобы",
         "Ауыл тұрғындарына көмек және ауылды дамыту бастамалары.",
         "Қызылорда облысы, Сырдария ауданы, Бесарық ауылы",
         "87000000005", 45),
        ("Жануарларды қорғау еріктілері",
         "Жануарларға қамқорлық, уақытша көмек және ақпарат тарату.",
         "Қызылорда қаласы", "87000000006", 35),
    ]
    for org in organizations:
        db.execute("""
            INSERT OR IGNORE INTO organizations
            (name,description,address,phone,volunteer_count)
            VALUES(?,?,?,?,?)
        """, org)

    # Бұрыннан бар ұйымдардың саны мен телефонын да жаңарту.
    for org in organizations:
        db.execute("""
            UPDATE organizations
            SET description=?, address=?, phone=?, volunteer_count=?
            WHERE name=?
        """, (org[1], org[2], org[3], org[4], org[0]))

    # Ұйымдардың карточкасында көрсетілетін жалпы байланыс нөмірі.
    # Жеке нөмір ұйымдардың жалған/үлгі нөмірлерінің орнына қойылмайды.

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
    return render_template_string(BASE, title=title, content=content, user=user,
                                  site_phone=SITE_PHONE)


BASE = r"""
<!doctype html>
<html lang="kk">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ title }} — Volunteer Hub</title>
<style>
:root{--navy:#17324d;--blue:#2563eb;--light:#f3f6fb;--green:#16845b;--red:#b42318}
*{box-sizing:border-box}body{margin:0;font-family:Arial,sans-serif;background:var(--light);color:#1d2939}
header{background:var(--navy);color:white;padding:16px 4%;display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
header a{color:white;text-decoration:none;margin:0 7px;font-size:14px}
.brand{font-weight:800;font-size:20px}nav{display:flex;flex-wrap:wrap;gap:4px}
main{max-width:1100px;margin:25px auto;padding:0 16px;min-height:70vh}
.hero{background:linear-gradient(120deg,#17324d,#2563eb);color:white;padding:32px;border-radius:18px;margin-bottom:20px}
.hero h1{font-size:30px;margin:0 0 10px}.hero p{line-height:1.6}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:15px}
.card{background:white;padding:18px;border-radius:14px;box-shadow:0 3px 14px #172b4d12;margin-bottom:14px}
.card h3{margin-top:0;color:var(--navy)}.muted{color:#667085;font-size:14px}
.btn,button{display:inline-block;background:var(--blue);color:white;border:0;border-radius:9px;padding:10px 15px;text-decoration:none;cursor:pointer;font-size:14px}
.btn.secondary{background:#475467}.btn.green{background:var(--green)}.btn.red{background:var(--red)}
input,textarea,select{width:100%;padding:11px;border:1px solid #d0d5dd;border-radius:8px;margin:6px 0 13px;font:inherit}
textarea{min-height:95px}label{font-weight:600;font-size:14px}
form.inline{display:inline}.flash{padding:12px;border-radius:8px;background:#e0edff;margin:10px 0}
table{width:100%;border-collapse:collapse;background:white}td,th{padding:10px;border-bottom:1px solid #eaecf0;text-align:left}
.stat{font-size:28px;font-weight:bold;color:var(--blue)}footer{text-align:center;padding:25px;color:#667085}
.badge{display:inline-block;padding:4px 8px;border-radius:20px;background:#e7f0ff;font-size:12px}
.admin-actions{display:flex;gap:7px;flex-wrap:wrap;margin-top:10px}
@media(max-width:600px){header{display:block}nav{margin-top:12px}.hero{padding:22px}.hero h1{font-size:24px}td,th{padding:7px;font-size:13px}}
#vh-bot-toggle{position:fixed;right:18px;bottom:18px;z-index:9999;border:0;border-radius:50px;padding:14px 18px;background:#17324d;color:#fff;box-shadow:0 5px 20px #0003;font-weight:bold}
#vh-bot-panel{display:none;position:fixed;right:18px;bottom:78px;width:min(350px,calc(100vw - 36px));max-height:72vh;overflow:auto;z-index:9999;background:#fff;border:1px solid #d0d5dd;border-radius:16px;box-shadow:0 8px 30px #0003;padding:16px}
#vh-bot-panel h3{margin:0 0 8px;color:#17324d}
#vh-bot-answer{display:none;background:#f3f6fb;border-radius:10px;padding:12px;line-height:1.5;white-space:pre-wrap;margin-top:10px}
#vh-bot-close{float:right;background:#475467;padding:5px 10px}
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
<footer>
 Volunteer Hub · Қызылорда волонтерлер порталы
 <p>Волонтерлерге арналған байланыс: <a href="tel:{{ site_phone }}">{{ site_phone }}</a></p>
</footer>

<button id="vh-bot-toggle" type="button" aria-label="Көмекші бот">💬 Көмекші</button>
<section id="vh-bot-panel" aria-label="Volunteer Hub көмекші боты">
  <button id="vh-bot-close" type="button">Жабу</button>
  <h3>Volunteer Hub көмекшісі</h3>
  <p class="muted">Төмендегі 30 сұрақтың бірін таңдаңыз. Жауабы осында шығады.</p>
  <label for="vh-bot-question">Сұрақты таңдаңыз</label>
  <select id="vh-bot-question"><option value="">— Сұрақты таңдаңыз —</option></select>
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
    ["Ұйымға қалай хабарласамын?","Ұйым карточкасындағы байланыс телефонын басыңыз. Волонтерлерге арналған жалпы байланыс нөмірі сайттың төменгі жағында көрсетіледі."],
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
    ["Қауіпсіздік үшін нені ескеру керек?","Құпиясөзді ешкімге бермеңіз. Кездесуді қоғамдық жерде және сенімді ересек адамның қатысуымен ұйымдастырыңыз."]
  ];
  const toggle=document.getElementById("vh-bot-toggle"), panel=document.getElementById("vh-bot-panel");
  const close=document.getElementById("vh-bot-close"), select=document.getElementById("vh-bot-question");
  const answer=document.getElementById("vh-bot-answer");
  if(!toggle||!panel||!close||!select||!answer)return;
  qa.forEach((item,index)=>{const o=document.createElement("option");o.value=String(index);o.textContent=(index+1)+". "+item[0];select.appendChild(o);});
  toggle.addEventListener("click",()=>{panel.style.display=panel.style.display==="block"?"none":"block";});
  close.addEventListener("click",()=>{panel.style.display="none";});
  select.addEventListener("change",()=>{if(select.value===""){answer.style.display="none";answer.textContent="";return;}
    answer.textContent=qa[Number(select.value)][1];answer.style.display="block";});
})();
</script>
</body></html>
"""


@app.route("/")
def index():
    db = get_db()
    event_count = db.execute("SELECT COUNT(*) n FROM events WHERE is_active=1").fetchone()["n"]
    org_count = db.execute("SELECT COUNT(*) n FROM organizations WHERE is_active=1").fetchone()["n"]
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
      <label>Телефон</label><input name="phone" placeholder="87000000000">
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
    rows = get_db().execute(
        "SELECT * FROM organizations WHERE is_active=1 ORDER BY name"
    ).fetchall()
    cards = ""
    for r in rows:
        phone = r["phone"] or SITE_PHONE
        cards += f"""<div class="card"><h3>{r['name']}</h3><p>{r['description']}</p>
        <p>📍 {r['address']}</p><p>☎ <a href="tel:{phone}">{phone}</a></p>
        <span class="badge">Еріктілер саны: {r['volunteer_count']}</span></div>"""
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
      FROM events e WHERE e.is_active=1 ORDER BY e.event_date,e.id
    """, (user["id"] if user else -1,)).fetchall()
    cards = ""
    for e in rows:
        full = e["joined"] >= e["capacity"]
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
        <p>Тіркелгендер: {e['joined']} / {e['capacity']} · Бос орын: {max(0,e['capacity']-e['joined'])} · Сағат: {e['hours_value']}</p>{action}</div>"""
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
    event = db.execute("SELECT * FROM events WHERE id=? AND is_active=1", (event_id,)).fetchone()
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
        <p>📍 {r['place']} · ☎ <a href="tel:{r['phone']}">{r['phone']}</a></p><span class="badge">{r['status']}</span></div>"""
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
        <p>📍 {r['place']} · Байланыс: {r['author']} · <a href="tel:{r['phone']}">{r['phone']}</a></p></div>"""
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
    events = db.execute("SELECT COUNT(*) n FROM events WHERE is_active=1").fetchone()["n"]
    joins = db.execute("SELECT COUNT(*) n FROM event_members").fetchone()["n"]
    attended = db.execute("SELECT COUNT(*) n FROM event_members WHERE attended=1").fetchone()["n"]
    orgs = db.execute("SELECT COUNT(*) n FROM organizations WHERE is_active=1").fetchone()["n"]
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


@app.route("/admin", methods=["GET", "POST"])
@admin_required
def admin():
    db = get_db()
    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "add_org":
            name = request.form.get("name", "").strip()
            description = request.form.get("description", "").strip()
            address = request.form.get("address", "").strip()
            phone = request.form.get("phone", "").strip()
            try:
                count = int(request.form.get("volunteer_count", "0"))
                if not name or count < 0:
                    raise ValueError
                db.execute("""INSERT INTO organizations(name,description,address,phone,volunteer_count,is_active)
                              VALUES(?,?,?,?,?,1)""", (name, description, address, phone, count))
                db.commit()
                flash("Ұйым қосылды.", "success")
            except (ValueError, sqlite3.IntegrityError):
                flash("Ұйым мәліметін тексеріңіз. Атауы қайталанбауы керек.", "warning")
        elif action == "add_event":
            title = request.form.get("title", "").strip()
            description = request.form.get("description", "").strip()
            place = request.form.get("place", "").strip()
            date = request.form.get("event_date", "").strip()
            try:
                capacity = int(request.form.get("capacity", "0"))
                hours = float(request.form.get("hours_value", "2"))
                datetime.strptime(date, "%Y-%m-%d")
                if not title or capacity < 1 or hours < 0:
                    raise ValueError
                db.execute("""INSERT INTO events(title,description,place,event_date,capacity,hours_value,created_by,is_active                             VALUES(?,?,?,?,?,?,?,1)""",
                           (title, description, place, date, capacity, hours, current_user()["id"]))
                db.commit()
                flash("Іс-шара қосылды.", "success")
            except (ValueError, TypeError):
                flash("Іс-шара мәліметтерін дұрыс толтырыңыз.", "warning")
        return redirect(url_for("admin"))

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

    orgs = db.execute("SELECT * FROM organizations ORDER BY is_active DESC,name").fetchall()
    org_rows = ""
    for o in orgs:
        status = "Белсенді" if o["is_active"] else "Өшірілген"
        buttons = ""
        if o["is_active"]:
            buttons = f"""<form class="inline" method="post" action="{url_for('toggle_org',org_id=o['id'])}">
            <input type="hidden" name="active" value="0"><button class="red">Өшіру</button></form>
            <form class="inline" method="post" action="{url_for('edit_org',org_id=o['id'])}">
            <input name="name" value="{o['name']}" required><input name="description" value="{o['description']}">
            <input name="address" value="{o['address']}"><input name="phone" value="{o['phone']}">
            <input type="number" min="0" name="volunteer_count" value="{o['volunteer_count']}">
            <button class="secondary">Өзгерту</button></form>"""
        else:
            buttons = f"""<form class="inline" method="post" action="{url_for('toggle_org',org_id=o['id'])}">
            <input type="hidden" name="active" value="1"><button class="green">Қайта қосу</button></form>"""
        org_rows += f"<tr><td>{o['name']}</td><td>{o['volunteer_count']}</td><td>{o['phone']}</td><td>{status}</td><td>{buttons}</td></tr>"

    evs = db.execute("SELECT * FROM events ORDER BY is_active DESC,event_date").fetchall()
    event_rows = ""
    for e in evs:
        status = "Белсенді" if e["is_active"] else "Өшірілген"
        if e["is_active"]:
            buttons = f"""<form class="inline" method="post" action="{url_for('toggle_event',event_id=e['id'])}">
            <input type="hidden" name="active" value="0"><button class="red">Өшіру</button></form>
            <form class="inline" method="post" action="{url_for('edit_event',event_id=e['id'])}">
            <input name="title" value="{e['title']}" required><input name="description" value="{e['description']}">
            <input name="place" value="{e['place']}"><input type="date" name="event_date" value="{e['event_date']}" required>
            <input type="number" min="1" name="capacity" value="{e['capacity']}">
            <input type="number" min="0" step="0.5" name="hours_value" value="{e['hours_value']}">
            <button class="secondary">Өзгерту</button></form>"""
        else:
            buttons = f"""<form class="inline" method="post" action="{url_for('toggle_event',event_id=e['id'])}">
            <input type="hidden" name="active" value="1"><button class="green">Қайта қосу</button></form>"""
        event_rows += f"<tr><td>{e['title']}</td><td>{e['event_date']}</td><td>{status}</td><td>{buttons}</td></tr>"

    content = f"""
    <h2>Әкімші панелі</h2>
    <div class="card"><h3>Жаңа ұйым қосу</h3><form method="post">
      <input type="hidden" name="action" value="add_org">
      <label>Ұйым атауы</label><input name="name" required>
      <label>Сипаттама</label><textarea name="description"></textarea>
      <label>Мекенжай</label><input name="address">
      <label>Телефон</label><input name="phone">
      <label>Волонтер саны</label><input type="number" min="0" name="volunteer_count" value="0">
      <button>Ұйым қосу</button></form></div>
    <div class="card"><h3>Жаңа іс-шара қосу</h3><form method="post">
      <input type="hidden" name="action" value="add_event">
      <label>Атауы</label><input name="title" required>
      <label>Сипаттамасы</label><textarea name="description"></textarea>
      <label>Өтетін орны</label><input name="place" required>
      <label>Күні</label><input type="date" name="event_date" required>
      <label>Қатысушы саны</label><input type="number" min="1" name="capacity" value="20">
      <label>Еріктілік сағаты</label><input type="number" min="0" step="0.5" name="hours_value" value="2">
      <button>Іс-шара қосу</button></form></div>
    <div class="card"><h3>Ұйымдарды басқару</h3><p class="muted">Өшіру ұйымды дерекқордан жоймайды. «Қайта қосу» арқылы қалпына келтіруге болады.</p>
      <table><tr><th>Ұйым</th><th>Адам</th><th>Телефон</th><th>Күйі</th><th>Әрекет</th></tr>{org_rows}</table></div>
    <div class="card"><h3>Іс-шараларды басқару</h3><p class="muted">Өшірілген іс-шара қайта қосылғанда бұрынғы тіркелушілері сақталады.</p>
      <table><tr><th>Іс-шара</th><th>Күні</th><th>Күйі</th><th>Әрекет</th></tr>{event_rows}</table></div>
    <div class="card"><h3>Іс-шараға қатысуды растау</h3>
      <table><tr><th>Ерікті</th><th>Іс-шара</th><th>Күні</th><th>Мәртебе</th><th>Әрекет</th></tr>{member_rows}</table></div>
    <div class="card"><h3>Заттар ұсынысын тексеру</h3>
      <table><tr><th>Зат</th><th>Байланыс</th><th>Орны</th><th>Әрекет</th></tr>{share_rows}</table></div>
    """
    return page("Әкімші панелі", content)


@app.route("/admin/org/<int:org_id>/toggle", methods=["POST"])
@admin_required
def toggle_org(org_id):
    active = 1 if request.form.get("active") == "1" else 0
    get_db().execute("UPDATE organizations SET is_active=? WHERE id=?", (active, org_id))
    get_db().commit()
    flash("Ұйым күйі жаңартылды.", "success")
    return redirect(url_for("admin"))


@app.route("/admin/org/<int:org_id>/edit", methods=["POST"])
@admin_required
def edit_org(org_id):
    name = request.form.get("name", "").strip()
    description = request.form.get("description", "").strip()
    address = request.form.get("address", "").strip()
    phone = request.form.get("phone", "").strip()
    try:
        count = int(request.form.get("volunteer_count", "0"))
        if not name or count < 0:
            raise ValueError
        get_db().execute("""UPDATE organizations SET name=?,description=?,address=?,phone=?,volunteer_count=?
                            WHERE id=?""", (name, description, address, phone, count, org_id))
        get_db().commit()
        flash("Ұйым мәліметтері жаңартылды.", "success")
    except (ValueError, sqlite3.IntegrityError):
        flash("Ұйым мәліметтерін тексеріңіз.", "warning")
    return redirect(url_for("admin"))


@app.route("/admin/event/<int:event_id>/toggle", methods=["POST"])
@admin_required
def toggle_event(event_id):
    active = 1 if request.form.get("active") == "1" else 0
    get_db().execute("UPDATE events SET is_active=? WHERE id=?", (active, event_id))
    get_db().commit() 
    flash("Іс-шараның күйі сәтті жаңартылды.", "success")
return redirect(url_for("admin"))
    @app.route("/admin/event/<int:event_id>/toggle", methods=["POST"])
@admin_required
def toggle_event(event_id):
    active = 1 if request.form.get("active") == "1" else 0

    db = get_db()
    db.execute(
        "UPDATE events SET is_active=? WHERE id=?",
        (active, event_id)
    )
    db.commit()

    flash("Іс-шараның күйі сәтті жаңартылды.", "success")
    return redirect(url_for("admin"))
