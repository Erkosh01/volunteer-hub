import os
import io
import sqlite3
from functools import wraps
from datetime import datetime
from flask import Flask, request, redirect, url_for, session, flash, render_template_string, g, send_file, abort
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key")
DB = os.environ.get("DATABASE_PATH", "volunteer_hub.db")

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(error=None):
    conn = g.pop("db", None)
    if conn:
        conn.close()

def init_db():
    with sqlite3.connect(DB) as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users(
          id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
          email TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
          phone TEXT DEFAULT '', city TEXT DEFAULT 'Қызылорда',
          is_admin INTEGER DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS organizations(
          id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
          category TEXT NOT NULL, description TEXT DEFAULT '',
          address TEXT DEFAULT '', contact TEXT DEFAULT '',
          members INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS events(
          id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
          description TEXT DEFAULT '', place TEXT DEFAULT '',
          event_date TEXT DEFAULT '', capacity INTEGER DEFAULT 30,
          created_by INTEGER
        );
        CREATE TABLE IF NOT EXISTS event_members(
          id INTEGER PRIMARY KEY AUTOINCREMENT, event_id INTEGER,
          user_id INTEGER, UNIQUE(event_id,user_id)
        );
        CREATE TABLE IF NOT EXISTS animal_posts(
          id INTEGER PRIMARY KEY AUTOINCREMENT, animal TEXT NOT NULL,
          kind TEXT NOT NULL, description TEXT DEFAULT '',
          location TEXT DEFAULT '', contact TEXT NOT NULL,
          author_id INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS help_requests(
          id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
          description TEXT DEFAULT '', contact TEXT NOT NULL,
          author_id INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS hours(
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
          amount REAL NOT NULL, note TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS certificates(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          cert_no TEXT UNIQUE NOT NULL,
          event_id INTEGER NOT NULL,
          user_id INTEGER NOT NULL,
          issued_at TEXT DEFAULT CURRENT_TIMESTAMP,
          UNIQUE(event_id, user_id)
        );
        CREATE TABLE IF NOT EXISTS share_posts(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          category TEXT NOT NULL, title TEXT NOT NULL,
          description TEXT DEFAULT '', condition_text TEXT DEFAULT '',
          location TEXT DEFAULT '', contact TEXT NOT NULL,
          owner_name TEXT NOT NULL, approved INTEGER DEFAULT 0,
          created TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS volunteer_requests(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          name TEXT NOT NULL, event_id INTEGER,
          contact_method TEXT NOT NULL, contact_value TEXT NOT NULL,
          message TEXT DEFAULT '', status TEXT DEFAULT 'Жаңа',
          created TEXT DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY(event_id) REFERENCES events(id)
        );
        """)
        # Қолданыстағы деректерді сақтай отырып, жаңа бағандарды қосу
        event_columns = [r[1] for r in con.execute("PRAGMA table_info(events)").fetchall()]
        if "hours_value" not in event_columns:
            con.execute("ALTER TABLE events ADD COLUMN hours_value REAL DEFAULT 2")
        member_columns = [r[1] for r in con.execute("PRAGMA table_info(event_members)").fetchall()]
        if "attended" not in member_columns:
            con.execute("ALTER TABLE event_members ADD COLUMN attended INTEGER DEFAULT 0")
        if "hours_awarded" not in member_columns:
            con.execute("ALTER TABLE event_members ADD COLUMN hours_awarded INTEGER DEFAULT 0")
        admin_email = os.environ.get("ADMIN_EMAIL", "admin@volunteer.kz")
        admin_pass = os.environ.get("ADMIN_PASSWORD", "ChangeMe123!")
        exists = con.execute("SELECT id FROM users WHERE email=?", (admin_email,)).fetchone()
        if not exists:
            con.execute("INSERT INTO users(name,email,password,is_admin) VALUES(?,?,?,1)",
                        ("Әкімші", admin_email, generate_password_hash(admin_pass)))

        # Қызылорда өңіріндегі бастапқы ұйымдар.
        # Қайта іске қосылғанда қайталанып қосылмауы үшін атауы бойынша тексеріледі.
        initial_organizations = [
            (
                "«Волонтеры Кызылорды» қоғамдық қоры",
                "Әлеуметтік көмек және қайырымдылық",
                "Әлеуметтік жағдайы төмен отбасыларға көмек көрсету, қайырымдылық акцияларын және қоғамдық іс-шараларды ұйымдастыру.",
                "Қызылорда қаласы, С. Толыбеков көшесі, 2Б",
                "+7 777 452 82 74",
                120
            ),
            (
                "Облыстық волонтерлер фронт-офисі",
                "Волонтерлерді үйлестіру",
                "Өңірдегі волонтерлік қызметті үйлестіру, еріктілерді біріктіру және қоғамдық бастамаларды қолдау.",
                "Қызылорда қаласы, Сол жағалау, 15А",
                "+7 775 930 50 40",
                85
            ),
            (
                "«Бесарық жастары» қоғамдық қоры",
                "Экология және әлеуметтік қолдау",
                "Жастар белсенділігін арттыру, ауылды дамыту, қайырымдылық жасау, қоршаған ортаны қорғау және көмекке мұқтаж адамдарды қолдау.",
                "Қызылорда облысы, Сырдария ауданы, Бесарық ауылы",
                "+7 747 722 12 32",
                65
            ),
            (
                "Zhomart Volunteers",
                "Қайырымдылық және әлеуметтік көмек",
                "Аз қамтылған отбасыларға қолдау көрсету, қайырымдылық іс-шараларын ұйымдастыру және әлеуметтік көмек көрсету.",
                "Қызылорда қаласы",
                "+7 771 338 44 90",
                90
            ),
            (
                "Pro bono қоғамдық ұйымы",
                "Құқықтық сауаттылық және әлеуметтік қолдау",
                "Тегін кәсіби кеңес беру, құқықтық сауаттылықты арттыру және әлеуметтік мәселелерді шешуге көмектесу.",
                "Қызылорда қаласы, Қазыбек би көшесі, 11",
                "+7 701 643 50 34",
                45
            ),
            (
                "QOSYL жастар орталығы",
                "Жастар және қоғамдық жобалар",
                "Жастардың шығармашылық, қоғамдық және әлеуметтік белсенділігін дамыту, волонтерлікке тарту және қоғамдық жобаларды қолдау.",
                "Қызылорда қаласы, Бейсеуов көшесі, 82",
                "+7 776 567 32 32",
                150
            )
        ]
        for organization in initial_organizations:
            con.execute(
                """INSERT INTO organizations(name,category,description,address,contact,members)
                   SELECT ?,?,?,?,?,?
                   WHERE NOT EXISTS (
                       SELECT 1 FROM organizations WHERE name=?
                   )""",
                organization + (organization[0],)
            )

init_db()

def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("uid"):
            flash("Алдымен жүйеге кіріңіз.")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapped

def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        user = db().execute("SELECT * FROM users WHERE id=?", (session.get("uid"),)).fetchone()
        if not user or not user["is_admin"]:
            flash("Бұл бөлім тек әкімшіге арналған.")
            return redirect(url_for("home"))
        return fn(*args, **kwargs)
    return wrapped

BASE = """
<!doctype html><html lang="kk"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }} | Volunteer Hub</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f6fb;color:#182235;font:16px Arial}
header{background:#102a43;color:white;padding:17px 5%;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}
header a{color:white;text-decoration:none;margin:5px}.wrap{max-width:1050px;margin:25px auto;padding:0 15px}
.hero,.card,form{background:white;border-radius:16px;padding:20px;margin:14px 0;box-shadow:0 5px 20px #102a4310}
.hero{background:linear-gradient(120deg,#123b5d,#167d78);color:white;padding:30px}
h1,h2{margin-top:0}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px}
input,textarea,select{width:100%;padding:12px;margin:7px 0 14px;border:1px solid #ccd5df;border-radius:9px;font:inherit}
button,.btn{display:inline-block;background:#087f75;color:white;border:0;border-radius:9px;padding:11px 16px;text-decoration:none;cursor:pointer}
small,.muted{color:#66758a}.hero .muted{color:#e2f3f2}.danger{color:#b42318}
.flash{background:#fff1cf;padding:12px;border-radius:9px;margin:10px 0}
footer{text-align:center;color:#718096;padding:25px}
.progress{height:12px;background:#e8edf3;border-radius:20px;overflow:hidden;margin:10px 0}
.progress span{display:block;height:100%;background:linear-gradient(90deg,#087f75,#22b8a7)}
.tag{display:inline-block;padding:5px 9px;border-radius:20px;background:#e5f5f2;color:#087f75;font-size:13px}
.chartbox{background:white;border-radius:16px;padding:18px;margin:14px 0;min-height:280px}
table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:9px;border-bottom:1px solid #e8edf3}

</style>
<header><b>🌱 Volunteer Hub</b><nav>
<a href="/">Басты бет</a><a href="/organizations">Ұйымдар</a><a href="/events">Іс-шаралар</a>
<a href="/animals">Жануарларға көмек</a><a href="/share">Заттармен бөлісу</a><a href="/volunteer">Волонтер болу</a><a href="/help">Көмек сұрау</a><a href="/stats">Статистика</a>
{% if user %}<a href="/profile">Профиль</a><a href="/logout">Шығу</a>{% else %}<a href="/login">Кіру</a><a href="/register">Тіркелу</a>{% endif %}
{% if user and user.is_admin %}<a href="/admin">Әкімші</a>{% endif %}
</nav></header><main class="wrap">
{% with messages=get_flashed_messages() %}{% for m in messages %}<div class="flash">{{m}}</div>{% endfor %}{% endwith %}
{{ content|safe }}</main><footer>Volunteer Hub · Қызылорда волонтерлер порталы<br>Байланыс: <a href="tel:+77470553007">+7 747 055 30 07</a></footer>
<!-- Volunteer Hub қалқымалы көмекші-боты -->
<style>
#vh-chat-launcher{position:fixed;right:20px;bottom:20px;z-index:9998;width:62px;height:62px;border:0;border-radius:50%;background:#087f75;color:#fff;font-size:27px;box-shadow:0 8px 26px #102a4340;cursor:pointer}
#vh-chat-panel{position:fixed;right:20px;bottom:94px;z-index:9999;width:min(370px,calc(100vw - 28px));height:min(570px,calc(100vh - 125px));background:#fff;border:1px solid #dce5ed;border-radius:18px;box-shadow:0 14px 45px #102a4330;display:none;overflow:hidden;flex-direction:column}
#vh-chat-panel.vh-open{display:flex}
.vh-chat-head{background:linear-gradient(120deg,#123b5d,#087f75);color:white;padding:15px;display:flex;align-items:center;justify-content:space-between}
.vh-chat-head strong{display:block;font-size:16px}.vh-chat-head small{color:#e2f3f2}
#vh-chat-close{background:transparent;color:white;font-size:24px;padding:2px 8px}
#vh-chat-messages{padding:13px;overflow:auto;flex:1;background:#f5f8fb}
.vh-msg{max-width:92%;padding:10px 12px;border-radius:13px;margin:8px 0;line-height:1.4;font-size:14px;white-space:pre-wrap}
.vh-msg.bot{background:white;border:1px solid #e3eaf0;color:#182235}
.vh-msg.user{background:#087f75;color:white;margin-left:auto}
#vh-chat-questions{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
.vh-question{background:white;color:#145b61;border:1px solid #c9e1df;padding:7px 9px;border-radius:15px;font-size:12px;text-align:left}
#vh-chat-form{display:flex;gap:7px;padding:10px;border-top:1px solid #e6edf2;background:white}
#vh-chat-input{min-width:0;flex:1;margin:0;padding:10px;border:1px solid #d4dee7;border-radius:10px;font-size:14px}
#vh-chat-send{padding:9px 13px}
.vh-chat-actions{display:flex;gap:8px;padding:0 10px 10px;background:#fff}
.vh-chat-actions a{flex:1;text-align:center;text-decoration:none;background:#e8f5f2;color:#087f75;border-radius:9px;padding:9px;font-size:13px;font-weight:bold}
@media(max-width:480px){#vh-chat-launcher{right:15px;bottom:15px}#vh-chat-panel{right:10px;bottom:85px;width:calc(100vw - 20px);height:min(570px,calc(100vh - 110px))}}
</style>
<button id="vh-chat-launcher" type="button" aria-label="Көмекші ботты ашу" title="Көмекші бот">💬</button>
<section id="vh-chat-panel" aria-label="Volunteer Hub көмекші боты">
  <div class="vh-chat-head">
    <div><strong>🌱 Volunteer Hub көмекшісі</strong><small>30 дайын сұрақ · Қазақша</small></div>
    <button id="vh-chat-close" type="button" aria-label="Жабу">×</button>
  </div>
  <div id="vh-chat-messages" aria-live="polite">
    <div class="vh-msg bot">Сәлеметсіз бе! 👋 Мен Volunteer Hub көмекшісімін. Төменнен сұрақ таңдаңыз немесе сұрағыңызды жазыңыз.</div>
    <div id="vh-chat-questions"></div>
  </div>
  <form id="vh-chat-form">
    <input id="vh-chat-input" type="text" maxlength="300" placeholder="Сұрағыңызды жазыңыз..." autocomplete="off">
    <button id="vh-chat-send" type="submit">Жіберу</button>
  </form>
  <div class="vh-chat-actions">
    <a href="tel:+77470553007">📞 Қоңырау шалу</a>
    <a href="tel:+77470553007">+7 747 055 30 07</a>
  </div>
</section>
<script>
(function(){
  const FAQ = [{q:'Волонтер деген кім?',a:'Волонтер — қоғамға пайдалы істерге өз еркімен көмектесетін адам.'},{q:'Қалай волонтер болуға болады?',a:'Сайтта тіркеліңіз немесе «Волонтер болу» бөлімі арқылы өтінім жіберіңіз.'},{q:'Сайтқа қалай тіркелемін?',a:'«Тіркелу» бөліміне өтіп, аты-жөніңізді, email және құпиясөзді енгізіңіз.'},{q:'Іс-шараға қалай қатысамын?',a:'«Іс-шаралар» бөліміне кіріп, таңдаған шараңыздағы қатысу батырмасын басыңыз. Алдымен жүйеге кіру қажет болуы мүмкін.'},{q:'Қатысу тегін бе?',a:'Volunteer Hub-та жарияланған волонтерлік шараларға қатысу шарттарын әр іс-шараның сипаттамасынан тексеріңіз. Ұйымдастырушыдан нақтылап алған дұрыс.'},{q:'Бірнеше іс-шараға қатысуға бола ма?',a:'Иә, кестеңіз сәйкес келсе, бірнеше іс-шараға қатысуға болады. Әр шараға жеке тіркеліңіз.'},{q:'Тіркелгеннен кейін не істеу керек?',a:'Іс-шараның күні мен мекенжайын тексеріп, ұйымдастырушының қосымша нұсқауларын күтіңіз.'},{q:'Қатысудан бас тартуға бола ма?',a:'Қатыса алмайтын болсаңыз, ұйымдастырушыға алдын ала хабарласыңыз.'},{q:'Іс-шарада орын саны шектеулі ме?',a:'Кейбір іс-шараларда орын саны шектеулі. Қолжетімді орын туралы ақпаратты іс-шара бетінен қараңыз.'},{q:'Өтінімімнің мәртебесін қалай білемін?',a:'Жеке кабинетіңізді тексеріңіз немесе іс-шара ұйымдастырушысымен байланысыңыз.'},{q:'Қызылордада қандай волонтерлік ұйымдар бар?',a:'«Ұйымдар» бөлімінде Volunteer Hub-та жарияланған ұйымдардың тізімі, бағыты және байланыс деректері көрсетіледі.'},{q:'Ұйымға қалай қосыламын?',a:'«Ұйымдар» бөлімінен ұйымды таңдап, көрсетілген байланыс нөмірі арқылы хабарласыңыз.'},{q:'Іс-шаралар қай жерде өтеді?',a:'Әр іс-шараның карточкасында өткізілетін орны көрсетіледі. Жолға шығар алдында мекенжайды нақтылаңыз.'},{q:'Іс-шаралардың күнін қайдан көремін?',a:'«Іс-шаралар» бөлімінде әр шараның күні көрсетіледі.'},{q:'Жануарларға көмек шарасына қалай қатысамын?',a:'«Жануарларға көмек» бөлімін ашып, хабарландыруды қараңыз немесе «Іс-шаралар» бөлімінен жануарларға қатысты шараны таңдаңыз.'},{q:'Бесарық ауылында волонтерлік жұмыс бар ма?',a:'Бесарыққа қатысты шаралар жарияланса, олар «Іс-шаралар» бөлімінде көрсетіледі. Қосымша ақпаратты ұйымдастырушыдан нақтылаңыз.'},{q:'Қарт адамдарға қалай көмектесуге болады?',a:'«Іс-шаралар» бөлімінен қарттарға көмек бағытындағы шараларды іздеңіз немесе волонтер болу өтінімін жіберіңіз.'},{q:'Қандай көмек түрлерін ұсынуға болады?',a:'Киім, кітап, ойыншық және жарамды тұрмыстық заттарды «Заттармен бөлісу» бөлімінде ұсынуға болады.'},{q:'Өзім жаңа іс-шара ұйымдастыра аламын ба?',a:'Сайттағы қолжетімді мүмкіндіктерге қарай әкімшімен байланысып, іс-шараны жариялау тәртібін нақтылаңыз.'},{q:'Ұйым туралы ақпаратты қайдан табамын?',a:'«Ұйымдар» бөліміне кіріңіз. Онда ұйымдардың сипаттамасы, мекенжайы және байланыс ақпараты беріледі.'},{q:'Сертификат қалай алынады?',a:'Сертификат іс-шараға қатысуы ұйымдастырушы немесе әкімші тарапынан расталғаннан кейін беріледі.'},{q:'Сертификатты PDF форматында жүктеуге бола ма?',a:'Иә. Сертификат берілген болса, профильдегі немесе сертификат сілтемесіндегі PDF жүктеу мүмкіндігін пайдаланыңыз.'},{q:'Сертификат қашан беріледі?',a:'Қатысу расталғаннан кейін сертификат жасалады. Нақты уақытын ұйымдастырушыдан біліңіз.'},{q:'Волонтерлік сағаттар қалай есептеледі?',a:'Сағаттар іс-шараға қатысу расталғанда ұйымдастырушы енгізген көлем бойынша есептеледі.'},{q:'Жеке кабинетке қалай кіремін?',a:'«Кіру» бөлімінде тіркелген email мен құпиясөзді енгізіңіз.'},{q:'Құпиясөзді ұмытып қалсам не істеймін?',a:'Құпиясөзді қалпына келтіру функциясы қолжетімді болмаса, сайт әкімшілігіне телефон арқылы хабарласыңыз.'},{q:'Киім-кешек немесе заттарды көмек ретінде беруге бола ма?',a:'Иә. «Заттармен бөлісу» бөлімінде заттың атауын, жағдайын, орналасқан жерін және байланыс дерегін көрсетіп өтінім жіберіңіз.'},{q:'Көмек сұрауын қалай жіберемін?',a:'«Көмек сұрау» бөліміне өтіп, өтініштің тақырыбын, сипаттамасын және байланыс нөмірін толтырыңыз.'},{q:'Сайт әкімшілігімен қалай байланысамын?',a:'Байланыс нөмірі: +7 747 055 30 07. Төмендегі «Қоңырау шалу» батырмасын басыңыз.'},{q:'Волонтерлік қызмет туралы қосымша ақпаратты қайдан аламын?',a:'Сайттың «Ұйымдар», «Іс-шаралар» және «Волонтер болу» бөлімдерін қараңыз. Қосымша сұрақ болса, +7 747 055 30 07 нөміріне хабарласыңыз.'}];
  const launcher=document.getElementById('vh-chat-launcher');
  const panel=document.getElementById('vh-chat-panel');
  const closeBtn=document.getElementById('vh-chat-close');
  const messages=document.getElementById('vh-chat-messages');
  const questions=document.getElementById('vh-chat-questions');
  const form=document.getElementById('vh-chat-form');
  const input=document.getElementById('vh-chat-input');
  function addMessage(text,who){
    const el=document.createElement('div');
    el.className='vh-msg '+who;
    el.textContent=text;
    messages.insertBefore(el,questions);
    messages.scrollTop=messages.scrollHeight;
  }
  function showQuestions(list){
    questions.replaceChildren();
    list.forEach(item=>{
      const b=document.createElement('button');
      b.type='button'; b.className='vh-question'; b.textContent=item.q;
      b.addEventListener('click',()=>answer(item));
      questions.appendChild(b);
    });
  }
  function answer(item){
    addMessage(item.q,'user');
    addMessage(item.a,'bot');
    showQuestions(FAQ);
  }
  function openChat(){panel.classList.add('vh-open');launcher.setAttribute('aria-expanded','true');input.focus();}
  function closeChat(){panel.classList.remove('vh-open');launcher.setAttribute('aria-expanded','false');}
  launcher.addEventListener('click',()=>panel.classList.contains('vh-open')?closeChat():openChat());
  closeBtn.addEventListener('click',closeChat);
  form.addEventListener('submit',function(e){
    e.preventDefault();
    const value=input.value.trim();
    if(!value)return;
    addMessage(value,'user');
    input.value='';
    const normalized=value.toLocaleLowerCase('kk');
    const words=normalized.split(/[\\s,?.!;:]+/).filter(w=>w.length>2);
    let best=null,score=0;
    FAQ.forEach(item=>{
      const hay=(item.q+' '+item.a).toLocaleLowerCase('kk');
      const current=words.reduce((n,w)=>n+(hay.includes(w)?1:0),0);
      if(current>score){score=current;best=item;}
    });
    if(best && score>0){
      addMessage(best.a,'bot');
    }else{
      addMessage('Бұл сұраққа дайын жауабым әзірге жоқ. Қосымша ақпарат алу үшін +7 747 055 30 07 нөміріне хабарласыңыз немесе төмендегі сұрақтардың бірін таңдаңыз.','bot');
    }
    messages.scrollTop=messages.scrollHeight;
  });
  showQuestions(FAQ);
})();
</script>
</html>
"""

def page(title, body, **kwargs):
    user = db().execute("SELECT * FROM users WHERE id=?", (session.get("uid"),)).fetchone() if session.get("uid") else None
    inner = render_template_string(body, user=user, **kwargs)
    return render_template_string(BASE, title=title, content=inner, user=user)

@app.route("/")
def home():
    con=db()
    stats={
      "users":con.execute("SELECT COUNT(*) FROM users WHERE is_admin=0").fetchone()[0],
      "orgs":con.execute("SELECT COUNT(*) FROM organizations").fetchone()[0],
      "events":con.execute("SELECT COUNT(*) FROM events").fetchone()[0],
      "animals":con.execute("SELECT COUNT(*) FROM animal_posts").fetchone()[0]}
    return page("Басты бет", """
    <section class="hero"><h1>Жақсылық жасауды бірге бастайық!</h1>
    <p class="muted">Қызылордадағы волонтерлерді, ұйымдарды және пайдалы бастамаларды біріктіретін платформа.</p>
    <a class="btn" href="/events">Іс-шараларды көру</a> <a class="btn" href="/stats">Статистиканы көру</a></section>
    <div class="grid">{% for k,v in stats.items() %}<div class="card"><h2>{{v}}</h2><span class="muted">{{ {'users':'Ерікті','orgs':'Ұйым','events':'Іс-шара','animals':'Жануарларға көмек жазбасы'}[k] }}</span></div>{% endfor %}</div>
    <div class="grid"><div class="card"><h2>🤝 Волонтерлік</h2><p>Қоғамдық шараларға қатысып, тәжірибе жинаңыз.</p><a href="/volunteer">Тіркелмей өтініш беру</a></div>
    <div class="card"><h2>🐾 Жануарларды қорғау</h2><p>Жануарларға көмек, асырап алу және жоғалған жануар туралы хабарландыру.</p><a href="/animals">Хабарландыруларды көру</a></div>
    <div class="card"><h2>👕 Заттармен бөлісу</h2><p>Киім, кітап және қолдануға жарамды заттарды мұқтаж адамдарға ұсыныңыз.</p><a href="/share">Зат ұсыну</a></div></div>
    """, stats=stats)

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method=="POST":
        name=request.form["name"].strip(); email=request.form["email"].strip().lower()
        password=request.form["password"]
        try:
            db().execute("INSERT INTO users(name,email,password,phone) VALUES(?,?,?,?)",
                         (name,email,generate_password_hash(password),request.form.get("phone","")))
            db().commit(); flash("Тіркелу сәтті аяқталды. Енді жүйеге кіріңіз.")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("Бұл email бұрын тіркелген.")
    return page("Тіркелу", """<form method="post"><h2>Тіркелу</h2>
    Аты-жөні<input name="name" required> Email<input type="email" name="email" required>
    Телефон<input name="phone"> Құпиясөз<input type="password" name="password" minlength="6" required>
    <button>Тіркелу</button></form>""")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method=="POST":
        u=db().execute("SELECT * FROM users WHERE email=?", (request.form["email"].lower(),)).fetchone()
        if u and check_password_hash(u["password"],request.form["password"]):
            session["uid"]=u["id"]; return redirect(url_for("home"))
        flash("Email немесе құпиясөз қате.")
    return page("Кіру", """<form method="post"><h2>Жүйеге кіру</h2>
    Email<input type="email" name="email" required> Құпиясөз<input type="password" name="password" required>
    <button>Кіру</button></form>""")

@app.route("/logout")
def logout():
    session.clear(); return redirect(url_for("home"))

@app.route("/organizations")
def organizations():
    rows=db().execute("SELECT * FROM organizations ORDER BY name").fetchall()
    total_members = sum(x["members"] or 0 for x in rows)
    return page("Ұйымдар", """<h1>Волонтерлік ұйымдар мен топтар</h1>
    <p class="muted">Ұйым саны: {{ rows|length }} · Көрсетілген еріктілер саны: {{ total_members }}. Мәліметтер пайдаланушы ұсынған ақпарат негізінде енгізілді.</p>
    {% for x in rows %}<div class="card"><h2>{{x.name}}</h2><b>{{x.category}}</b><p>{{x.description}}</p>
    <p>📍 {{x.address}} · 👥 {{x.members}} мүше</p><p>Байланыс: {{x.contact}}</p><a class="btn" href="tel:{{x.contact}}">Қоңырау шалу</a></div>{% else %}<div class="card">Әзірге ұйымдар қосылмаған.</div>{% endfor %}""", rows=rows, total_members=total_members)

@app.route("/events", methods=["GET","POST"])
def events():
    if request.method=="POST":
        if not session.get("uid"): return redirect(url_for("login"))
        db().execute("INSERT INTO events(title,description,place,event_date,capacity,created_by,hours_value) VALUES(?,?,?,?,?,?,?)",
          (request.form["title"],request.form.get("description",""),request.form.get("place",""),
           request.form.get("event_date",""),max(1,int(request.form.get("capacity",30))),session["uid"],
           max(0.5, float(request.form.get("hours_value",2)))))
        db().commit(); return redirect(url_for("events"))
    rows=db().execute("""SELECT e.*, (SELECT COUNT(*) FROM event_members m WHERE m.event_id=e.id) joined
                         FROM events e ORDER BY e.event_date""").fetchall()
    return page("Іс-шаралар", """<h1>Волонтерлік іс-шаралар</h1>
    {% if user %}<form method="post"><h2>Жаңа іс-шара қосу</h2>Атауы<input name="title" required>
    Сипаттамасы<textarea name="description"></textarea>Өтетін орны<input name="place">
    Күні<input type="date" name="event_date">Қатысушы шегі<input type="number" name="capacity" value="30" min="1">
    Волонтерлік сағат<input type="number" name="hours_value" value="2" min="0.5" step="0.5">
    <button>Жариялау</button></form>{% endif %}
    {% for e in rows %}<div class="card"><h2>{{e.title}}</h2><p>{{e.description}}</p>
    <p>📍 {{e.place}} · 📅 {{e.event_date}} · 👥 {{e.joined}}/{{e.capacity}} · ⏱ {{e.hours_value or 2}} сағат</p>
    <div class="progress"><span style="width:{{ (e.joined * 100 / e.capacity) if e.capacity else 0 }}%"></span></div>
    {% if user and e.joined < e.capacity %}<form method="post" action="/join/{{e.id}}" style="box-shadow:none;padding:0;margin:8px 0"><button>Қатысу</button></form>{% elif e.joined >= e.capacity %}<b class="danger">Орын жоқ — тіркелу жабық</b>{% endif %}
    {% if e.joined < e.capacity %}<a class="btn" href="/volunteer?event_id={{e.id}}">Тіркелмей өтініш беру</a>{% endif %}
    {% if user and user.is_admin %}<a class="btn" href="/admin/event/{{e.id}}">Қатысушыларды басқару</a>{% endif %}</div>
    {% else %}<div class="card">Іс-шара әзірге жоқ.</div>{% endfor %}""", rows=rows)

@app.route("/join/<int:event_id>", methods=["POST"])
@login_required
def join(event_id):
    con = db()
    try:
        # Бір мезетте бірнеше адам тіркелсе де орын санын асырмау
        con.execute("BEGIN IMMEDIATE")
        e = con.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone()
        if not e:
            con.rollback()
            flash("Іс-шара табылмады.")
        else:
            already = con.execute(
                "SELECT id FROM event_members WHERE event_id=? AND user_id=?",
                (event_id, session["uid"])
            ).fetchone()
            count = con.execute(
                "SELECT COUNT(*) FROM event_members WHERE event_id=?", (event_id,)
            ).fetchone()[0]
            if already:
                con.rollback()
                flash("Сіз бұл іс-шараға тіркелгенсіз.")
            elif count >= e["capacity"]:
                con.rollback()
                flash("Қатысушы саны толды. Тіркелу жабық.")
            else:
                con.execute("INSERT INTO event_members(event_id,user_id) VALUES(?,?)",
                            (event_id, session["uid"]))
                con.commit()
                flash("Іс-шараға сәтті тіркелдіңіз.")
    except sqlite3.Error:
        con.rollback()
        flash("Тіркелу кезінде қате шықты. Қайталап көріңіз.")
    return redirect(url_for("events"))

@app.route("/animals", methods=["GET","POST"])
def animals():
    if request.method=="POST":
        db().execute("INSERT INTO animal_posts(animal,kind,description,location,contact,author_id) VALUES(?,?,?,?,?,?)",
          (request.form["animal"],request.form["kind"],request.form.get("description",""),
           request.form.get("location",""),request.form["contact"],session.get("uid")))
        db().commit(); flash("Хабарландыру жарияланды."); return redirect(url_for("animals"))
    rows=db().execute("SELECT * FROM animal_posts ORDER BY id DESC").fetchall()
    return page("Жануарларға көмек", """<h1>🐾 Жануарларды қорғау бөлімі</h1>
    <div class="card"><b>Маңызды:</b> жануарды жаңа иесіне беру кезінде ата-анаңыздың/қамқоршыңыздың немесе жануарларға жауапты ересек адамның қатысуын қамтамасыз етіңіз. Кездесуді қоғамдық жерде ұйымдастырып, үй мекенжайын ашық жарияламаңыз.</div>
    <form method="post"><h2>Хабарландыру жариялау (тіркелу қажет емес)</h2>Жануар түрі<input name="animal" placeholder="Ит, мысық..." required>
    Хабарландыру түрі<select name="kind"><option>Көмек қажет</option><option>Жаңа иесін іздеу / асырап алу</option><option>Асырап алу</option><option>Жоғалған жануар</option><option>Табылған жануар</option><option>Еріктілер іздейміз</option></select>
    Сипаттамасы<textarea name="description"></textarea>Орналасқан жері<input name="location">
    Байланыс телефоны немесе email<input name="contact" required><button>Жариялау</button></form>
    {% for x in rows %}<div class="card"><h2>{{x.animal}} · {{x.kind}}</h2><p>{{x.description}}</p><p>📍 {{x.location}} · ☎ {{x.contact}}</p>
    {% if '@' in x.contact %}<a class="btn" href="mailto:{{x.contact}}">Email жазу</a>{% else %}<a class="btn" href="tel:{{x.contact}}">Қоңырау шалу</a>{% endif %}</div>
    {% else %}<div class="card">Хабарландыру жоқ.</div>{% endfor %}""", rows=rows)

@app.route("/help", methods=["GET","POST"])
def help_board():
    if request.method=="POST":
        if not session.get("uid"): return redirect(url_for("login"))
        db().execute("INSERT INTO help_requests(title,description,contact,author_id) VALUES(?,?,?,?)",
          (request.form["title"],request.form.get("description",""),request.form["contact"],session["uid"]))
        db().commit(); return redirect(url_for("help_board"))
    rows=db().execute("SELECT * FROM help_requests ORDER BY id DESC").fetchall()
    return page("Көмек сұрау", """<h1>Көмек сұрау тақтасы</h1>
    {% if user %}<form method="post">Тақырып<input name="title" required>Толық ақпарат<textarea name="description"></textarea>
    Байланыс<input name="contact" required><button>Жариялау</button></form>{% endif %}
    {% for x in rows %}<div class="card"><h2>{{x.title}}</h2><p>{{x.description}}</p><p>Байланыс: {{x.contact}}</p></div>{% else %}<div class="card">Сұраныс жоқ.</div>{% endfor %}""", rows=rows)

@app.route("/share", methods=["GET", "POST"])
def share_board():
    if request.method == "POST":
        owner = request.form.get("owner_name", "").strip()
        title = request.form.get("title", "").strip()
        contact = request.form.get("contact", "").strip()
        if not owner or not title or not contact:
            flash("Аты-жөніңізді, зат атауын және байланыс дерегін толтырыңыз.")
        else:
            db().execute("""INSERT INTO share_posts(category,title,description,condition_text,location,contact,owner_name)
                          VALUES(?,?,?,?,?,?,?)""",
                         (request.form.get("category", "Киім"), title,
                          request.form.get("description", "").strip(),
                          request.form.get("condition_text", "").strip(),
                          request.form.get("location", "").strip(), contact, owner))
            db().commit()
            flash("Ұсынысыңыз әкімші тексеруіне жіберілді. Жарияланған соң тізімде көрінеді.")
            return redirect(url_for("share_board"))
    rows = db().execute("SELECT * FROM share_posts WHERE approved=1 ORDER BY id DESC").fetchall()
    return page("Заттармен бөлісу", """
    <h1>👕 Заттармен бөлісу</h1>
    <p>Қолдануға жарамды киім, аяқкиім, кітап, ойыншық және тұрмыстық заттарды басқа адамдарға тегін ұсыныңыз.</p>
    <form method="post"><h2>Зат ұсыну</h2>
      Аты-жөніңіз<input name="owner_name" required maxlength="80">
      Санат<select name="category"><option>Киім</option><option>Аяқкиім</option><option>Кітап</option><option>Ойыншық</option><option>Тұрмыстық зат</option><option>Басқа</option></select>
      Заттың атауы<input name="title" required maxlength="120" placeholder="Мысалы: балалар күртесі">
      Жағдайы<input name="condition_text" placeholder="Жақсы күйде, таза...">
      Сипаттамасы<textarea name="description" maxlength="1000"></textarea>
      Қала/аудан<input name="location" placeholder="Мысалы: Қызылорда қаласы">
      Байланыс телефоны немесе email<input name="contact" required maxlength="120">
      <button>Ұсыну</button></form>
    <h2>Ұсынылған заттар</h2>
    {% for x in rows %}<div class="card"><span class="tag">{{x.category}}</span><h2>{{x.title}}</h2>
      <p>{{x.description}}</p><p>Жағдайы: {{x.condition_text or 'Көрсетілмеген'}}</p>
      <p>📍 {{x.location or 'Орналасуы нақтыланады'}}</p><p>Ұсынған: {{x.owner_name}}</p>
      <p>Байланыс: {{x.contact}}</p>
      {% if '@' in x.contact %}<a class="btn" href="mailto:{{x.contact}}">Email жазу</a>{% else %}<a class="btn" href="tel:{{x.contact}}">Қоңырау шалу</a>{% endif %}
    </div>{% else %}<div class="card">Әзірге ұсынылған зат жоқ.</div>{% endfor %}
    <p class="muted">Жарияланым әкімші мақұлдағаннан кейін көрсетіледі. Зат тегін беріледі; төлем деректерін жібермеңіз.</p>
    """, rows=rows)


@app.route("/volunteer", methods=["GET", "POST"])
def volunteer_interest():
    events = db().execute("""SELECT e.id,e.title,e.event_date,e.place,e.capacity,
        (SELECT COUNT(*) FROM event_members m WHERE m.event_id=e.id) joined
        FROM events e ORDER BY e.event_date""").fetchall()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        method = request.form.get("contact_method", "Телефон")
        contact = request.form.get("contact_value", "").strip()
        event_id = request.form.get("event_id") or None
        if not name or not contact:
            flash("Атыңыз бен телефон немесе email дерегін енгізіңіз.")
        else:
            if event_id:
                selected = db().execute("SELECT capacity,(SELECT COUNT(*) FROM event_members WHERE event_id=events.id) joined FROM events WHERE id=?", (event_id,)).fetchone()
                if not selected or selected["joined"] >= selected["capacity"]:
                    flash("Бұл іс-шарада орын қалмаған немесе іс-шара табылмады.")
                    return redirect(url_for("volunteer_interest"))
            db().execute("INSERT INTO volunteer_requests(name,event_id,contact_method,contact_value,message) VALUES(?,?,?,?,?)",
                         (name, event_id, method, contact, request.form.get("message", "").strip()))
            db().commit()
            flash("Өтінішіңіз қабылданды! Ұйымдастырушы сізбен телефон немесе email арқылы байланысады.")
            return redirect(url_for("volunteer_interest"))
    selected_event = request.args.get("event_id", "")
    return page("Волонтер болу", """
    <h1>🤝 Волонтер болу</h1>
    <div class="card"><h2>Сайтқа тіркелмей қатысу</h2>
      <p>Аккаунт ашу міндетті емес. Өтініш қалдырыңыз — ұйымдастырушы көрсеткен байланыс тәсіліңіз арқылы хабарласады.</p>
      <form method="post">Аты-жөніңіз<input name="name" required maxlength="100">
        Қай іс-шараға қатысқыңыз келеді?<select name="event_id"><option value="">Әзірге нақтыламадым</option>
        {% for e in events if e.joined < e.capacity %}<option value="{{e.id}}" {% if selected_event|string == e.id|string %}selected{% endif %}>{{e.title}} — {{e.event_date}} ({{e.joined}}/{{e.capacity}})</option>{% endfor %}</select>
        Байланыс тәсілі<select name="contact_method"><option>Телефон</option><option>Email</option></select>
        Телефон нөміріңіз немесе email<input name="contact_value" required maxlength="120" placeholder="+7... немесе name@example.com">
        Қосымша ақпарат<textarea name="message" maxlength="1000" placeholder="Қай бағытта көмектесе аласыз?"></textarea>
        <button>Өтініш жіберу</button></form>
    </div>
    <div class="card"><h2>Басқа байланысу жолдары</h2>
      <p>Ұйымдар бөлімінен волонтерлік ұйымның телефон нөмірін тауып, тікелей қоңырау шалуға болады.</p>
      <a href="/organizations">Волонтерлік ұйымдардың байланыстары</a>
    </div>
    <p class="muted">Өтініш жіберу іс-шараға автоматты тіркелу немесе сертификат алу дегенді білдірмейді. Қатысуыңызды ұйымдастырушы бөлек растайды.</p>
    """, events=events, selected_event=selected_event)


@app.route("/profile", methods=["GET","POST"])
@login_required
def profile():
    if request.method=="POST":
        db().execute("INSERT INTO hours(user_id,amount,note) VALUES(?,?,?)",
                     (session["uid"],float(request.form["amount"]),request.form.get("note","")))
        db().commit()
    u=db().execute("SELECT * FROM users WHERE id=?", (session["uid"],)).fetchone()
    total=db().execute("SELECT COALESCE(SUM(amount),0) FROM hours WHERE user_id=?", (session["uid"],)).fetchone()[0]
    joined=db().execute("SELECT COUNT(*) FROM event_members WHERE user_id=?", (session["uid"],)).fetchone()[0]
    certs=db().execute("""SELECT c.cert_no,c.id,e.title,c.issued_at FROM certificates c
                          JOIN events e ON e.id=c.event_id WHERE c.user_id=? ORDER BY c.id DESC""",
                       (session["uid"],)).fetchall()
    return page("Профиль", """<div class="card"><h1>{{u.name}}</h1><p>{{u.email}} · {{u.phone}}</p>
    <h2>{{total}} волонтерлік сағат</h2><p>{{joined}} іс-шараға тіркелгенсіз.</p></div>
    <div class="card"><h2>🏅 Менің сертификаттарым</h2>
    {% for c in certs %}<p><b>{{c.title}}</b> · {{c.cert_no}} · <a href="/certificate/{{c.id}}/pdf">PDF жүктеу</a></p>
    {% else %}<p class="muted">Әзірге сертификат жоқ. Іс-шараға қатысуыңызды әкімші растағаннан кейін пайда болады.</p>{% endfor %}</div>
    <form method="post"><h2>Волонтерлік сағат қосу</h2>Сағат саны<input type="number" name="amount" min="0.5" step="0.5" required>
    Атқарылған жұмыс<input name="note"><button>Сақтау</button></form>""", u=u,total=total,joined=joined,certs=certs)

@app.route("/admin", methods=["GET","POST"])
@admin_required
def admin():
    if request.method=="POST":
        db().execute("""INSERT INTO organizations(name,category,description,address,contact,members)
        VALUES(?,?,?,?,?,?)""",(request.form["name"],request.form["category"],request.form.get("description",""),
        request.form.get("address",""),request.form.get("contact",""),int(request.form.get("members",0))))
        db().commit(); flash("Ұйым қосылды.")
    orgs=db().execute("SELECT * FROM organizations ORDER BY id DESC").fetchall()
    events_admin=db().execute("""SELECT e.*,(SELECT COUNT(*) FROM event_members m WHERE m.event_id=e.id) joined
                                 FROM events e ORDER BY e.event_date DESC""").fetchall()
    pending_shares=db().execute("SELECT * FROM share_posts WHERE approved=0 ORDER BY id DESC").fetchall()
    volunteer_requests=db().execute("""SELECT v.*,e.title AS event_title FROM volunteer_requests v
                                     LEFT JOIN events e ON e.id=v.event_id ORDER BY v.id DESC""").fetchall()
    return page("Әкімші", """<h1>Әкімші панелі</h1><form method="post"><h2>Ұйым/волонтерлік топ қосу</h2>
    Атауы<input name="name" required>Бағыты<select name="category"><option>Қоғамдық волонтерлік</option>
    <option>Жануарларды қорғау</option><option>Экологиялық</option><option>Медициналық</option>
    <option>Әлеуметтік көмек</option><option>Жастар ұйымы</option><option>Басқа</option></select>
    Сипаттамасы<textarea name="description"></textarea>Мекенжайы<input name="address">
    Байланыс<input name="contact">Мүшелер саны<input type="number" name="members" min="0" value="0">
    <button>Ұйымды сақтау</button></form><h2>Қосылған ұйымдар</h2>
    {% for x in orgs %}<div class="card">{{x.name}} — {{x.category}} — {{x.members}} мүше</div>{% else %}<p>Әзірге ұйым жоқ.</p>{% endfor %}
    <h2>Іс-шаралар және қатысуды растау</h2>
    {% for e in events_admin %}<div class="card"><b>{{e.title}}</b><p>{{e.joined}}/{{e.capacity}} орын · {{e.event_date}}</p>
    <a class="btn" href="/admin/event/{{e.id}}">Қатысушыларды басқару</a></div>{% else %}<p>Іс-шара жоқ.</p>{% endfor %}
    <h2>Заттармен бөлісу — мақұлдауды күтіп тұрғандар</h2>
    {% for x in pending_shares %}<div class="card"><b>{{x.title}}</b> · {{x.category}}<p>{{x.description}}</p><p>{{x.owner_name}} · {{x.contact}}</p>
      <form method="post" action="/admin/share/{{x.id}}/approve"><button>Жариялауға рұқсат беру</button></form></div>
    {% else %}<p>Күтіп тұрған ұсыныс жоқ.</p>{% endfor %}
    <h2>Тіркелмей волонтер болуға өтініштер</h2>
    {% for v in volunteer_requests %}<div class="card"><b>{{v.name}}</b> · {{v.event_title or 'Іс-шара таңдалмаған'}}
      <p>{{v.contact_method}}: {{v.contact_value}}</p><p>{{v.message}}</p>
      {% if v.contact_method == 'Email' %}<a href="mailto:{{v.contact_value}}">Email жіберу</a>{% else %}<a href="tel:{{v.contact_value}}">Қоңырау шалу</a>{% endif %}
    </div>{% else %}<p>Әзірге өтініш жоқ.</p>{% endfor %}
    <p><a href="/stats">Графикалық статистика →</a></p>""", orgs=orgs,events_admin=events_admin,pending_shares=pending_shares,volunteer_requests=volunteer_requests)


@app.route("/admin/share/<int:post_id>/approve", methods=["POST"])
@admin_required
def approve_share(post_id):
    db().execute("UPDATE share_posts SET approved=1 WHERE id=?", (post_id,))
    db().commit()
    flash("Зат туралы ұсыныс жарияланды.")
    return redirect(url_for("admin"))


@app.route("/admin/event/<int:event_id>", methods=["GET"])
@admin_required
def admin_event(event_id):
    event = db().execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone()
    if not event:
        abort(404)
    people = db().execute("""SELECT m.id AS member_id,m.attended,m.hours_awarded,
                            u.id AS user_id,u.name,u.email
                            FROM event_members m JOIN users u ON u.id=m.user_id
                            WHERE m.event_id=? ORDER BY u.name""", (event_id,)).fetchall()
    return page("Қатысушылар", """
    <div class="card"><h1>{{event.title}}</h1><p>{{event.event_date}} · {{event.place}}</p>
    <p>Қатысушылар: {{people|length}} / {{event.capacity}}</p>
    {% for p in people %}<div class="card">
      <b>{{p.name}}</b><p>{{p.email}}</p>
      {% if p.attended %}<span class="tag">Қатысуы расталды</span>
        <a href="/certificate/{{p.user_id}}/{{event.id}}/pdf">Сертификатты жүктеу</a>
      {% else %}<span class="tag">Расталмаған</span>
        <form method="post" action="/admin/attendance/{{event.id}}/{{p.user_id}}" style="box-shadow:none;padding:0">
          <button>Қатысқанын растау және сертификат беру</button>
        </form>
      {% endif %}
    </div>{% else %}<p>Әзірге тіркелген адам жоқ.</p>{% endfor %}
    <a href="/admin">Әкімші панеліне қайту</a></div>
    """, event=event, people=people)


@app.route("/admin/attendance/<int:event_id>/<int:user_id>", methods=["POST"])
@admin_required
def approve_attendance(event_id, user_id):
    con = db()
    member = con.execute("""SELECT m.*,e.title,e.hours_value FROM event_members m
                            JOIN events e ON e.id=m.event_id
                            WHERE m.event_id=? AND m.user_id=?""",
                         (event_id, user_id)).fetchone()
    if not member:
        flash("Қатысушы табылмады.")
        return redirect(url_for("admin_event", event_id=event_id))
    if not member["attended"]:
        con.execute("UPDATE event_members SET attended=1,hours_awarded=1 WHERE event_id=? AND user_id=?",
                    (event_id, user_id))
        con.execute("INSERT INTO hours(user_id,amount,note) VALUES(?,?,?)",
                    (user_id, float(member["hours_value"] or 2), "Расталған іс-шара: " + member["title"]))
        cur = con.execute("INSERT INTO certificates(cert_no,event_id,user_id) VALUES(?,?,?)",
                          ("TEMP-" + datetime.now().strftime("%Y%m%d%H%M%S%f"), event_id, user_id))
        cert_id = cur.lastrowid
        cert_no = "VH-" + str(cert_id).zfill(6)
        con.execute("UPDATE certificates SET cert_no=? WHERE id=?", (cert_no, cert_id))
        con.commit()
        flash("Қатысу расталды. Сертификат дайын.")
    else:
        flash("Бұл қатысушының қатысуы бұрын расталған.")
    return redirect(url_for("admin_event", event_id=event_id))


@app.route("/certificate/<int:cert_id>/pdf")
@login_required
def certificate_pdf_by_id(cert_id):
    cert = db().execute("""SELECT c.*,u.name,e.title,e.event_date,e.hours_value
                           FROM certificates c JOIN users u ON u.id=c.user_id
                           JOIN events e ON e.id=c.event_id WHERE c.id=?""",
                        (cert_id,)).fetchone()
    if not cert:
        abort(404)
    current = db().execute("SELECT is_admin FROM users WHERE id=?", (session["uid"],)).fetchone()
    if cert["user_id"] != session["uid"] and not (current and current["is_admin"]):
        abort(403)
    return make_certificate_pdf(cert)


@app.route("/certificate/<int:user_id>/<int:event_id>/pdf")
@login_required
def certificate_pdf_by_event(user_id, event_id):
    current = db().execute("SELECT is_admin FROM users WHERE id=?", (session["uid"],)).fetchone()
    if not current or not current["is_admin"]:
        abort(403)
    cert = db().execute("""SELECT c.*,u.name,e.title,e.event_date,e.hours_value
                           FROM certificates c JOIN users u ON u.id=c.user_id
                           JOIN events e ON e.id=c.event_id
                           WHERE c.user_id=? AND c.event_id=?""", (user_id,event_id)).fetchone()
    if not cert:
        abort(404)
    return make_certificate_pdf(cert)


def make_certificate_pdf(cert):
    try:
        from reportlab.pdfgen import canvas
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        import qrcode
    except ImportError:
        flash("PDF жасауға қажетті кітапханалар орнатылмаған. requirements.txt файлын жаңартыңыз.")
        return redirect(url_for("profile"))

    output = io.BytesIO()
    width, height = landscape(A4)
    pdf = canvas.Canvas(output, pagesize=(width, height))
    # Қазақ әріптерін дұрыс көрсету үшін DejaVuSans.ttf қарпі болса тіркеледі.
    font_name = "Helvetica"
    font_candidates = [
        os.path.join(os.path.dirname(__file__), "DejaVuSans.ttf"),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed.ttf"
    ]
    for font_path in font_candidates:
        if os.path.exists(font_path):
            try:
                pdfmetrics.registerFont(TTFont("VolunteerUnicode", font_path))
                font_name = "VolunteerUnicode"
                break
            except Exception:
                pass

    # Жақтауы және безендірілуі
    pdf.setLineWidth(3)
    pdf.setStrokeColorRGB(0.05, 0.40, 0.38)
    pdf.rect(25, 25, width-50, height-50)
    pdf.setLineWidth(1)
    pdf.setStrokeColorRGB(0.65, 0.78, 0.76)
    pdf.rect(34, 34, width-68, height-68)
    pdf.setFillColorRGB(0.06, 0.25, 0.36)
    pdf.setFont(font_name, 29)
    pdf.drawCentredString(width/2, height-105, "СЕРТИФИКАТ")
    pdf.setFillColorRGB(0.05, 0.48, 0.43)
    pdf.setFont(font_name, 13)
    pdf.drawCentredString(width/2, height-135, "БЕЛСЕНДІ ҚАТЫСҚАНЫ ҮШІН")
    pdf.setFillColorRGB(0.12, 0.16, 0.22)
    pdf.setFont(font_name, 15)
    pdf.drawCentredString(width/2, height-190, "Осы сертификат беріледі:")
    pdf.setFont(font_name, 25)
    pdf.drawCentredString(width/2, height-230, cert["name"])
    pdf.setFont(font_name, 14)
    pdf.drawCentredString(width/2, height-270, "«" + cert["title"] + "» іс-шарасына қатысқаны үшін")
    pdf.drawCentredString(width/2, height-298, "Волонтерлік сағат: " + str(cert["hours_value"] or 2))
    pdf.drawCentredString(width/2, height-326, "Өткізілген күні: " + (cert["event_date"] or "Күні көрсетілмеген"))
    pdf.setFont(font_name, 11)
    pdf.drawString(65, 70, "Сертификат № " + cert["cert_no"])
    pdf.drawString(65, 52, "Volunteer Hub · Қызылорда")
    pdf.drawRightString(width-65, 70, "Ұйымдастырушы: __________________")
    # QR код сертификатты тексеру бетіне апарады
    verify_url = url_for("verify_certificate", cert_no=cert["cert_no"], _external=True)
    qr_img = qrcode.make(verify_url)
    qr_buffer = io.BytesIO()
    qr_img.save(qr_buffer, format="PNG")
    qr_buffer.seek(0)
    from reportlab.lib.utils import ImageReader
    pdf.drawImage(ImageReader(qr_buffer), width-145, 48, width=75, height=75, preserveAspectRatio=True)
    pdf.showPage()
    pdf.save()
    output.seek(0)
    return send_file(output, mimetype="application/pdf", as_attachment=True,
                     download_name=cert["cert_no"] + ".pdf")


@app.route("/verify/<cert_no>")
def verify_certificate(cert_no):
    cert = db().execute("""SELECT c.cert_no,c.issued_at,u.name,e.title,e.event_date,e.hours_value
                           FROM certificates c JOIN users u ON u.id=c.user_id
                           JOIN events e ON e.id=c.event_id WHERE c.cert_no=?""",
                        (cert_no,)).fetchone()
    if not cert:
        return page("Сертификат", "<div class=
