import os, re, hashlib, secrets, threading, time as pytime, csv, io
from datetime import datetime, date, time, timedelta
from zoneinfo import ZoneInfo
from functools import wraps
from flask import Flask, Response, jsonify, request, session, send_from_directory, send_file
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv
import mysql.connector

load_dotenv()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND = os.path.join(ROOT, "frontend")
TZ = ZoneInfo(os.getenv("APP_TIMEZONE", "Asia/Manila"))
app = Flask(__name__, static_folder=FRONTEND, static_url_path="")
app.secret_key = os.getenv("SECRET_KEY") or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")

def db():
    return mysql.connector.connect(host=os.getenv("DB_HOST","127.0.0.1"),
        port=int(os.getenv("DB_PORT","3306")), user=os.getenv("DB_USER","root"),
        password=os.getenv("DB_PASSWORD",""), database=os.getenv("DB_NAME","rfid_attendance_python"))

def run(sql, args=(), one=False, commit=False):
    cn=db(); cur=cn.cursor(dictionary=True)
    try:
        cur.execute(sql,args)
        result=cur.fetchone() if one else cur.fetchall()
        if commit: cn.commit()
        return result, cur.lastrowid, cur.rowcount
    except:
        if commit: cn.rollback()
        raise
    finally:
        cur.close(); cn.close()

def now(): return datetime.now(TZ)
def today(): return now().date()
def uid_clean(v): return re.sub(r"[^0-9A-F]", "", str(v or "").upper())
def fail(msg, code=400): return jsonify(error=msg), code
def current_user():
    if "user_id" not in session: return None
    return run("SELECT id,username,full_name,role,student_id FROM users WHERE id=%s AND is_active=1",
               (session["user_id"],), True)[0]
def login_required(fn):
    @wraps(fn)
    def inner(*a,**k):
        if not current_user(): return fail("Please log in.",401)
        return fn(*a,**k)
    return inner
def roles(*allowed):
    def deco(fn):
        @wraps(fn)
        @login_required
        def inner(*a,**k):
            u=current_user()
            if u["role"] not in allowed: return fail("You do not have permission.",403)
            return fn(*a,**k)
        return inner
    return deco
def owns_class(class_id, user):
    c=run("SELECT * FROM classes WHERE id=%s AND is_active=1",(class_id,),True)[0]
    return c and (user["role"]=="admin" or c["professor_id"]==user["id"]), c
def as_time(v):
    """MySQL TIME columns arrive as timedelta; convert to datetime.time."""
    if isinstance(v, timedelta):
        sec=int(v.total_seconds()); return time((sec//3600)%24,(sec%3600)//60,sec%60)
    if isinstance(v, str):
        p=[int(x) for x in v.split(":")]+[0,0]; return time(p[0],p[1],p[2])
    return v
def status_at(moment, cls):
    start=datetime.combine(moment.date(), as_time(cls["school_start"]), TZ)
    grace_end=start+timedelta(minutes=int(cls["late_grace_minutes"]))
    cutoff=datetime.combine(moment.date(), as_time(cls["absent_cutoff"]), TZ)+timedelta(minutes=1)-timedelta(microseconds=1)
    return "on_time" if moment <= grace_end else ("late" if moment <= cutoff else "absent")
# ---------- Class schedule: which class is in session at a given moment ----------
EARLY_MINUTES=max(0,int(os.getenv("EARLY_SCAN_MINUTES","15")))      # taps this long before the start count for that class
DEVICE_ONLINE_SECONDS=max(5,int(os.getenv("DEVICE_ONLINE_SECONDS","10")))  # reader is "online" if it checked in this recently
def minutes_of(v):
    t=as_time(v); return t.hour*60+t.minute
def class_end_min(cls):
    """Minute of day when the class session ends. Older classes without an end time end with their absent cutoff."""
    if cls.get("school_end") is not None: return minutes_of(cls["school_end"])
    return minutes_of(cls["absent_cutoff"])+1
def class_day_set(cls):
    return {x.strip() for x in str(cls.get("schedule_days") or "").split(",") if x.strip()}
def runs_on(cls,day):
    """True if the class meets on this date. Classes with no days set are treated as meeting every day."""
    days=class_day_set(cls)
    return (not days) or DAYS[(day.weekday()+1)%7] in days
def class_phase(cls,moment):
    """'live' while the session runs, 'early' in the early-arrival window before it, else None."""
    if not runs_on(cls,moment.date()): return None
    m=moment.hour*60+moment.minute; s0=minutes_of(cls["school_start"])
    if s0<=m<class_end_min(cls): return "live"
    if s0-EARLY_MINUTES<=m<s0: return "early"
    return None
def pick_class(candidates,moment):
    """Of the classes a student is enrolled in, the one that should receive a tap at this moment."""
    live=[];early=[]
    for c in candidates:
        ph=class_phase(c,moment)
        if ph=="live": live.append(c)
        elif ph=="early": early.append(c)
    pool=live or early
    return min(pool,key=lambda c:(minutes_of(c["school_start"]),c["id"])) if pool else None
def resolve_class_for_student(student_id,moment):
    rows=run("""SELECT c.* FROM class_enrollments e JOIN classes c ON c.id=e.class_id
        WHERE e.student_id=%s AND e.is_active=1 AND c.is_active=1""",(student_id,))[0]
    return pick_class(rows,moment)
def hhmm_of(v):
    mins=minutes_of(v); return f"{mins//60:02d}:{mins%60:02d}"
def parse_moment(stamp):
    try:
        moment=datetime.fromisoformat(str(stamp).replace("Z","+00:00")) if stamp else now()
        return moment.astimezone(TZ) if moment.tzinfo else moment.replace(tzinfo=TZ)
    except ValueError: return now()

def bootstrap():
    name=os.getenv("BOOTSTRAP_ADMIN_USERNAME","").strip()
    password=os.getenv("BOOTSTRAP_ADMIN_PASSWORD","")
    if name and password and len(password)>=10:
        exists=run("SELECT id FROM users WHERE username=%s",(name,),True)[0]
        if not exists:
            run("INSERT INTO users(username,full_name,password_hash,role) VALUES(%s,%s,%s,'admin')",
                (name,os.getenv("BOOTSTRAP_ADMIN_NAME","Administrator"),generate_password_hash(password)),commit=True)

def ensure_device():
    """The reader is identified by DEVICE_API_KEY. Make sure a devices row exists,
    otherwise class selection fails with 'No active reader device is registered'."""
    key=os.getenv("DEVICE_API_KEY","")
    if not key: return
    h=hashlib.sha256(key.encode()).hexdigest()
    if run("SELECT id FROM devices WHERE api_key_hash=%s",(h,),True)[0]: return
    first=run("SELECT id FROM devices ORDER BY id LIMIT 1",one=True)[0]
    if first: run("UPDATE devices SET api_key_hash=%s,is_active=1 WHERE id=%s",(h,first["id"]),commit=True)
    else: run("INSERT INTO devices(device_name,api_key_hash) VALUES('Main RFID Reader',%s)",(h,),commit=True)

DAYS=["Sun","Mon","Tue","Wed","Thu","Fri","Sat"]
def clean_days(v):
    """Accept 'Mon,Wed' or ['Mon','Wed']; return canonical Sun..Sat order."""
    items=v if isinstance(v,(list,tuple)) else str(v or "").split(",")
    chosen={str(x).strip()[:3].title() for x in items}
    return ",".join(d for d in DAYS if d in chosen)

class ApiError(Exception):
    def __init__(self,msg,code=400): super().__init__(msg); self.msg=msg; self.code=code

def ddl(statements):
    """Run schema statements (no result sets) on their own connection."""
    cn=db(); cur=cn.cursor()
    try:
        for sql in statements: cur.execute(sql)
        cn.commit()
    finally:
        cur.close(); cn.close()

def has_column(table,column):
    n=run("""SELECT COUNT(*) n FROM information_schema.columns
        WHERE table_schema=DATABASE() AND table_name=%s AND column_name=%s""",(table,column),True)[0]["n"]
    return bool(n)

def has_constraint(table,name):
    return bool(run("""SELECT COUNT(*) n FROM information_schema.table_constraints
        WHERE table_schema=DATABASE() AND table_name=%s AND constraint_name=%s""",(table,name),True)[0]["n"])

def migrate():
    """Upgrade an existing database in place so schema.sql does not have to be re-run."""
    ddl(["""CREATE TABLE IF NOT EXISTS departments (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          code VARCHAR(30) NOT NULL,
          name VARCHAR(160) NOT NULL,
          created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
          UNIQUE KEY uq_department_code (code),
          UNIQUE KEY uq_department_name (name)) ENGINE=InnoDB""",
         """CREATE TABLE IF NOT EXISTS courses (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          department_id BIGINT UNSIGNED NOT NULL,
          code VARCHAR(30) NOT NULL,
          name VARCHAR(160) NOT NULL,
          created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
          UNIQUE KEY uq_course_code (code),
          CONSTRAINT fk_course_department FOREIGN KEY (department_id) REFERENCES departments(id)) ENGINE=InnoDB""",
         """CREATE TABLE IF NOT EXISTS sections (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          course_id BIGINT UNSIGNED NOT NULL,
          name VARCHAR(60) NOT NULL,
          created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
          UNIQUE KEY uq_section_name (course_id,name),
          CONSTRAINT fk_section_course FOREIGN KEY (course_id) REFERENCES courses(id)) ENGINE=InnoDB"""])
    if not has_column("students","course_id"):
        ddl(["ALTER TABLE students ADD COLUMN course_id BIGINT UNSIGNED NULL AFTER course_section",
             "ALTER TABLE students ADD CONSTRAINT fk_student_course FOREIGN KEY (course_id) REFERENCES courses(id)"])
    if not has_column("students","section_id"):
        ddl(["ALTER TABLE students ADD COLUMN section_id BIGINT UNSIGNED NULL AFTER course_id",
             "ALTER TABLE students ADD CONSTRAINT fk_student_section FOREIGN KEY (section_id) REFERENCES sections(id)"])
    if not has_column("classes","schedule_days"):
        ddl(["ALTER TABLE classes ADD COLUMN schedule_days VARCHAR(40) NOT NULL DEFAULT '' AFTER section"])
    # A "class" (subject) is now separate from its teaching assignments. Each row in `classes`
    # is one assignment: class + section + professor + days/time. Attendance, enrollments and
    # reader state keep pointing at classes.id, so nothing downstream changes.
    ddl(["""CREATE TABLE IF NOT EXISTS class_catalog (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          code VARCHAR(50) NOT NULL,
          name VARCHAR(160) NOT NULL,
          subject VARCHAR(160) NOT NULL DEFAULT '',
          created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
          UNIQUE KEY uq_catalog_code (code)) ENGINE=InnoDB"""])
    if not has_column("classes","catalog_id"):
        ddl(["ALTER TABLE classes ADD COLUMN catalog_id BIGINT UNSIGNED NULL AFTER id"])
    if not has_column("classes","section_id"):
        ddl(["ALTER TABLE classes ADD COLUMN section_id BIGINT UNSIGNED NULL AFTER section"])
    # Existing classes become entries in the class list (idempotent, safe to repeat).
    ddl(["""INSERT INTO class_catalog(code,name,subject)
            SELECT class_code,class_name,subject FROM classes
            WHERE catalog_id IS NULL AND class_code NOT IN (SELECT code FROM class_catalog)""",
         """UPDATE classes c JOIN class_catalog k ON k.code=c.class_code
            SET c.catalog_id=k.id WHERE c.catalog_id IS NULL"""])
    if not has_constraint("classes","fk_class_catalog"):
        ddl(["ALTER TABLE classes ADD CONSTRAINT fk_class_catalog FOREIGN KEY (catalog_id) REFERENCES class_catalog(id)"])
    if not has_constraint("classes","fk_class_section"):
        ddl(["ALTER TABLE classes ADD CONSTRAINT fk_class_section FOREIGN KEY (section_id) REFERENCES sections(id)"])
    if not has_constraint("classes","uq_class_section"):
        ddl(["ALTER TABLE classes ADD CONSTRAINT uq_class_section UNIQUE (catalog_id,section_id)"])
    width=run("""SELECT character_maximum_length n FROM information_schema.columns
        WHERE table_schema=DATABASE() AND table_name='classes' AND column_name='class_code'""",one=True)[0]
    if width and width["n"]<120:
        ddl(["ALTER TABLE classes MODIFY class_code VARCHAR(120) NOT NULL"])

    # Prototype-defense additions: student accounts, year level, and device heartbeat.
    if not has_column("students", "year_level"):
        ddl(["ALTER TABLE students ADD COLUMN year_level VARCHAR(40) NULL AFTER full_name"])
    if not has_column("users", "student_id"):
        ddl(["ALTER TABLE users ADD COLUMN student_id BIGINT UNSIGNED NULL AFTER role"])
    ddl(["ALTER TABLE users MODIFY COLUMN role ENUM('admin','professor','student') NOT NULL"])
    idx=run("SELECT COUNT(*) n FROM information_schema.statistics WHERE table_schema=DATABASE() AND table_name='users' AND index_name='uq_users_student_id'",one=True)[0]["n"]
    if not idx:
        ddl(["ALTER TABLE users ADD UNIQUE KEY uq_users_student_id (student_id)"])
    if not has_constraint("users", "fk_users_student"):
        ddl(["ALTER TABLE users ADD CONSTRAINT fk_users_student FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE SET NULL"])
    if not has_column("devices", "last_seen_at"):
        ddl(["ALTER TABLE devices ADD COLUMN last_seen_at DATETIME NULL AFTER active_class_id"])
    # Schedule-driven reader: every class session has an end time; the reader reports its health.
    if not has_column("classes","school_end"):
        ddl(["ALTER TABLE classes ADD COLUMN school_end TIME NULL AFTER school_start"])
    for col,spec in (("last_ip","VARCHAR(45) NULL"),("wifi_rssi","INT NULL"),("queued_scans","INT NULL"),("firmware","VARCHAR(40) NULL")):
        if not has_column("devices",col): ddl([f"ALTER TABLE devices ADD COLUMN {col} {spec}"])

def device_ok():
    expected=os.getenv("DEVICE_API_KEY","")
    given=request.headers.get("x-device-key","")
    return bool(expected) and secrets.compare_digest(expected.encode(),given.encode())

@app.errorhandler(mysql.connector.IntegrityError)
def on_integrity(e):
    m=str(e).lower()
    if "rfid_uid" in m: msg="That RFID UID is already assigned to another student."
    elif "student_no" in m: msg="That student number already exists."
    elif "username" in m: msg="That username is already taken."
    elif "class_code" in m: msg="That class code already exists."
    elif "uq_catalog_code" in m: msg="That class code already exists."
    elif "uq_class_section" in m: msg="This class is already assigned to that section."
    elif "uq_department_code" in m: msg="That department code already exists."
    elif "uq_department_name" in m: msg="That department name already exists."
    elif "uq_course_code" in m: msg="That course code already exists."
    elif "uq_section_name" in m: msg="That section already exists in this course."
    else: msg="This record conflicts with an existing one."
    return fail(msg,409)
@app.errorhandler(ApiError)
def on_api_error(e): return fail(e.msg,e.code)
@app.errorhandler(mysql.connector.Error)
def on_db_error(e): return fail("Database error. Check that MySQL is running and the .env settings are correct.",500)
@app.errorhandler(KeyError)
def on_missing_field(e): return fail(f"Missing required field: {e.args[0]}")

@app.get("/")
def home(): return send_from_directory(FRONTEND,"index.html")
@app.get("/api/health")
def health(): return jsonify(ok=True,service="Attendify Python API",time=now().isoformat())

@app.post("/api/login")
def api_login():
    d=request.get_json(silent=True) or {}
    u=run("SELECT * FROM users WHERE username=%s AND is_active=1",(d.get("username","").strip(),),True)[0]
    if not u or not check_password_hash(u["password_hash"],d.get("password","")): return fail("Invalid username or password.",401)
    session.clear(); session["user_id"]=u["id"]
    return jsonify(user={"id":u["id"],"username":u["username"],"full_name":u["full_name"],"role":u["role"],"student_id":u.get("student_id")})
RATE={}; RATE_LOCK=threading.Lock()
def rate_limited(key,limit,window):
    """Allow at most `limit` calls per `window` seconds for this key (per process, in memory)."""
    t=pytime.time()
    with RATE_LOCK:
        hits=[x for x in RATE.get(key,[]) if t-x<window]
        if len(hits)>=limit: RATE[key]=hits; return True
        hits.append(t); RATE[key]=hits; return False

@app.post("/api/student-register")
def student_register():
    """Create a student portal account. RFID assignment remains admin-only."""
    if rate_limited("register:"+(request.remote_addr or ""),20,3600):
        return fail("Too many registration attempts. Please try again later.",429)
    d=request.get_json(silent=True) or {}
    student_no=str(d.get("student_no") or "").strip()[:50]
    full_name=str(d.get("full_name") or "").strip()[:160]
    year_level=str(d.get("year_level") or "").strip()[:40]
    password=str(d.get("password") or "")
    if not student_no or not full_name or not year_level:
        return fail("Student ID, full name, and year level are required.")
    if len(password)<10:
        return fail("Password must be at least 10 characters.")
    cn=db(); cur=cn.cursor(dictionary=True)
    try:
        cur.execute("SELECT id,full_name,is_active FROM students WHERE student_no=%s FOR UPDATE",(student_no,))
        student=cur.fetchone()
        if student:
            if not student["is_active"]:
                return fail("This student profile is inactive. Please contact the administrator.",403)
            if str(student["full_name"]).strip().casefold()!=full_name.casefold():
                return fail("The name does not match the student record. Please ask the admin or instructor to verify your details.",409)
            sid=student["id"]
            cur.execute("SELECT id FROM users WHERE student_id=%s OR username=%s",(sid,student_no))
            if cur.fetchone(): return fail("An account already exists for this student ID. Please sign in instead.",409)
            cur.execute("UPDATE students SET year_level=%s WHERE id=%s",(year_level,sid))
        else:
            cur.execute("INSERT INTO students(student_no,full_name,year_level,course_section) VALUES(%s,%s,%s,'')",
                        (student_no,full_name,year_level))
            sid=cur.lastrowid
        cur.execute("INSERT INTO users(username,full_name,password_hash,role,student_id) VALUES(%s,%s,%s,'student',%s)",
                    (student_no,full_name,generate_password_hash(password),sid))
        cn.commit()
        return jsonify(ok=True,message="Student account created. The administrator must assign your RFID card.",username=student_no),201
    except mysql.connector.IntegrityError:
        cn.rollback(); return fail("That student ID already has an account or is already registered.",409)
    finally:
        cur.close(); cn.close()

@app.post("/api/logout")
@login_required
def logout(): session.clear(); return jsonify(ok=True)
@app.get("/api/me")
def me():
    u=current_user()
    return jsonify(user=u,active_class_id=session.get("active_class_id") if u else None)
@app.get("/api/users")
@roles("admin")
def users():
    rows=run("SELECT id,username,full_name,role,is_active FROM users WHERE role IN ('admin','professor') ORDER BY full_name")[0]
    return jsonify(users=rows)
@app.post("/api/users")
@roles("admin")
def create_user():
    d=request.get_json() or {}; role=d.get("role")
    if role not in ("admin","professor"): return fail("Invalid role.")
    if not d.get("username") or not d.get("full_name") or len(d.get("password",""))<10: return fail("Enter username, full name, and a password of at least 10 characters.")
    run("INSERT INTO users(username,full_name,password_hash,role) VALUES(%s,%s,%s,%s)",
        (d["username"].strip(),d["full_name"].strip(),generate_password_hash(d["password"]),role),commit=True)
    return jsonify(ok=True),201


@app.put("/api/users/<int:uid>")
@roles("admin")
def update_user(uid):
    d=request.get_json() or {}
    if not d.get("full_name") or not d.get("username"): return fail("Username and full name are required.")
    run("UPDATE users SET username=%s,full_name=%s WHERE id=%s",
        (d["username"].strip(),d["full_name"].strip(),uid),commit=True)
    return jsonify(ok=True)

@app.post("/api/users/<int:uid>/active")
@roles("admin")
def set_user_active(uid):
    d=request.get_json() or {}; active=1 if d.get("active") else 0
    target=run("SELECT id,role,is_active FROM users WHERE id=%s", (uid,), True)[0]
    if not target: return fail("Account not found.",404)
    if uid == current_user()["id"] and not active: return fail("You cannot deactivate your own account.")
    if target["role"]=="admin" and not active:
        count=run("SELECT COUNT(*) total FROM users WHERE role='admin' AND is_active=1",one=True)[0]["total"]
        if count <= 1: return fail("The last active administrator cannot be deactivated.")
    run("UPDATE users SET is_active=%s WHERE id=%s",(active,uid),commit=True)
    return jsonify(ok=True)

@app.delete("/api/users/<int:uid>")
@roles("admin")
def delete_user(uid):
    target=run("SELECT id,role FROM users WHERE id=%s",(uid,),True)[0]
    if not target: return fail("Account not found.",404)
    if uid == current_user()["id"]: return fail("You cannot delete your own account.")
    if target["role"] == "admin":
        count=run("SELECT COUNT(*) total FROM users WHERE role='admin' AND is_active=1",one=True)[0]["total"]
        if count <= 1: return fail("The last administrator cannot be deleted.")
    linked=run("SELECT COUNT(*) total FROM classes WHERE professor_id=%s",(uid,),True)[0]["total"]
    if linked: return fail("This account is assigned to one or more classes. Reassign or remove those classes before deleting it.",409)
    run("DELETE FROM users WHERE id=%s",(uid,),commit=True)
    return jsonify(ok=True)

def resolve_course(d):
    """Validate course_id/section_id from a request; return (course_id, section_id, label)."""
    cid=to_int(d.get("course_id")); sid=to_int(d.get("section_id"))
    if not cid: return None,None,None
    course=run("SELECT id,code FROM courses WHERE id=%s",(cid,),True)[0]
    if not course: raise ApiError("Selected course does not exist.",404)
    section=None
    if sid:
        section=run("SELECT id,name FROM sections WHERE id=%s AND course_id=%s",(sid,cid),True)[0]
        if not section: raise ApiError("That section does not belong to the selected course.")
    label=course["code"]+(" - "+section["name"] if section else "")
    return cid,(section["id"] if section else None),label

@app.get("/api/students")
@roles("admin","professor")
def students():
    q="%"+request.args.get("q","").strip()+"%"
    include_inactive = current_user()["role"] == "admin" and request.args.get("all") == "1"
    where=["(s.student_no LIKE %s OR s.full_name LIKE %s)"]; args=[q,q]
    if not include_inactive: where.append("s.is_active=1")
    course=request.args.get("course_id","").strip(); section=request.args.get("section_id","").strip()
    if course=="none": where.append("s.course_id IS NULL")
    elif course.isdigit(): where.append("s.course_id=%s"); args.append(int(course))
    if section=="none": where.append("s.section_id IS NULL")
    elif section.isdigit(): where.append("s.section_id=%s"); args.append(int(section))
    if request.args.get("rfid")=="none": where.append("(s.rfid_uid IS NULL OR s.rfid_uid='')")
    rows=run(f"""SELECT s.id,s.student_no,s.full_name,s.year_level,s.course_section,s.rfid_uid,s.is_active,
                s.course_id,s.section_id,c.code course_code,c.name course_name,
                sc.name section_name,d.name department_name
                FROM students s
                LEFT JOIN courses c ON c.id=s.course_id
                LEFT JOIN sections sc ON sc.id=s.section_id
                LEFT JOIN departments d ON d.id=c.department_id
                WHERE {" AND ".join(where)}
                ORDER BY s.full_name LIMIT 300""",tuple(args))[0]
    return jsonify(students=rows)
@app.post("/api/students")
@roles("admin")
def add_student():
    d=request.get_json() or {}
    if not all(d.get(k) for k in ("student_no","full_name")): return fail("Student number and full name are required.")
    uid=uid_clean(d.get("rfid_uid"))
    cid,sid,label=resolve_course(d)
    if label is None: label=d.get("course_section","").strip()
    run("INSERT INTO students(student_no,full_name,year_level,course_section,course_id,section_id,rfid_uid) VALUES(%s,%s,%s,%s,%s,%s,%s)",
        (d["student_no"].strip(),d["full_name"].strip(),str(d.get("year_level") or "").strip() or None,label,cid,sid,uid or None),commit=True)
    return jsonify(ok=True),201
@app.put("/api/students/<int:sid>")
@roles("admin")
def edit_student(sid):
    d=request.get_json() or {}; uid=uid_clean(d.get("rfid_uid"))
    cur=run("SELECT course_section,course_id,section_id,year_level FROM students WHERE id=%s",(sid,),True)[0]
    if not cur: return fail("Student not found.",404)
    if "course_id" in d:
        cid,secid,label=resolve_course(d)
        if label is None: label=d.get("course_section","").strip()
    else:  # older callers: keep whatever course the student already has
        cid,secid,label=cur["course_id"],cur["section_id"],d.get("course_section",cur["course_section"])
    # Keep the year level unless the request sends one (e.g. assigning a card must not erase it).
    year=str(d["year_level"] or "").strip()[:40] or None if "year_level" in d else cur["year_level"]
    run("UPDATE students SET student_no=%s,full_name=%s,year_level=%s,course_section=%s,course_id=%s,section_id=%s,rfid_uid=%s WHERE id=%s",
        (d["student_no"],d["full_name"],year,label,cid,secid,uid or None,sid),commit=True)
    return jsonify(ok=True)
@app.post("/api/students/<int:sid>/course")
@roles("admin")
def set_student_course(sid):
    """Assign (or clear, with course_id=null) a student's course and section."""
    d=request.get_json() or {}
    if not run("SELECT id FROM students WHERE id=%s",(sid,),True)[0]: return fail("Student not found.",404)
    cid,secid,label=resolve_course(d)
    run("UPDATE students SET course_id=%s,section_id=%s,course_section=%s WHERE id=%s",
        (cid,secid,label or "",sid),commit=True)
    return jsonify(ok=True)

# ---------- Departments / courses / sections ----------
def clean_text(d,key,label,max_len):
    v=str(d.get(key) or "").strip()
    if not v: raise ApiError(f"{label} is required.")
    if len(v)>max_len: raise ApiError(f"{label} must be {max_len} characters or fewer.")
    return v

@app.get("/api/org")
@roles("admin")
def org_tree():
    depts=run("SELECT id,code,name FROM departments ORDER BY name")[0]
    courses=run("""SELECT c.id,c.department_id,c.code,c.name,
        (SELECT COUNT(*) FROM students s WHERE s.course_id=c.id AND s.is_active=1) student_count
        FROM courses c ORDER BY c.name""")[0]
    sections=run("""SELECT sc.id,sc.course_id,sc.name,
        (SELECT COUNT(*) FROM students s WHERE s.section_id=sc.id AND s.is_active=1) student_count
        FROM sections sc ORDER BY sc.name""")[0]
    for c in courses: c["sections"]=[x for x in sections if x["course_id"]==c["id"]]
    for dp in depts: dp["courses"]=[c for c in courses if c["department_id"]==dp["id"]]
    return jsonify(departments=depts)

@app.post("/api/departments")
@roles("admin")
def add_department():
    d=request.get_json() or {}
    run("INSERT INTO departments(code,name) VALUES(%s,%s)",
        (clean_text(d,"code","Department code",30).upper(),clean_text(d,"name","Department name",160)),commit=True)
    return jsonify(ok=True),201
@app.put("/api/departments/<int:did>")
@roles("admin")
def edit_department(did):
    d=request.get_json() or {}
    run("UPDATE departments SET code=%s,name=%s WHERE id=%s",
        (clean_text(d,"code","Department code",30).upper(),clean_text(d,"name","Department name",160),did),commit=True)
    return jsonify(ok=True)
@app.delete("/api/departments/<int:did>")
@roles("admin")
def delete_department(did):
    if not run("SELECT id FROM departments WHERE id=%s",(did,),True)[0]: return fail("Department not found.",404)
    n=run("SELECT COUNT(*) n FROM courses WHERE department_id=%s",(did,),True)[0]["n"]
    if n: return fail("This department still has courses. Delete or move its courses first.",409)
    run("DELETE FROM departments WHERE id=%s",(did,),commit=True)
    return jsonify(ok=True)

def relabel_students_for_course(course_id):
    sync_assignments("sc.course_id=%s",(course_id,))
    run("""UPDATE students s JOIN courses c ON c.id=s.course_id LEFT JOIN sections sc ON sc.id=s.section_id
        SET s.course_section=CONCAT(c.code,IF(sc.name IS NULL,'',CONCAT(' - ',sc.name)))
        WHERE s.course_id=%s""",(course_id,),commit=True)

@app.post("/api/courses")
@roles("admin")
def add_course():
    d=request.get_json() or {}; did=to_int(d.get("department_id"))
    if not did or not run("SELECT id FROM departments WHERE id=%s",(did,),True)[0]: return fail("Select a valid department.")
    run("INSERT INTO courses(department_id,code,name) VALUES(%s,%s,%s)",
        (did,clean_text(d,"code","Course code",30).upper(),clean_text(d,"name","Course name",160)),commit=True)
    return jsonify(ok=True),201
@app.put("/api/courses/<int:cid>")
@roles("admin")
def edit_course(cid):
    d=request.get_json() or {}
    if not run("SELECT id FROM courses WHERE id=%s",(cid,),True)[0]: return fail("Course not found.",404)
    run("UPDATE courses SET code=%s,name=%s WHERE id=%s",
        (clean_text(d,"code","Course code",30).upper(),clean_text(d,"name","Course name",160),cid),commit=True)
    relabel_students_for_course(cid)
    return jsonify(ok=True)
@app.delete("/api/courses/<int:cid>")
@roles("admin")
def delete_course(cid):
    if not run("SELECT id FROM courses WHERE id=%s",(cid,),True)[0]: return fail("Course not found.",404)
    if run("SELECT COUNT(*) n FROM students WHERE course_id=%s",(cid,),True)[0]["n"]:
        return fail("Students are enrolled in this course. Move or remove them first.",409)
    if run("SELECT COUNT(*) n FROM sections WHERE course_id=%s",(cid,),True)[0]["n"]:
        return fail("This course still has sections. Delete its sections first.",409)
    run("DELETE FROM courses WHERE id=%s",(cid,),commit=True)
    return jsonify(ok=True)

@app.post("/api/sections")
@roles("admin")
def add_section():
    d=request.get_json() or {}; cid=to_int(d.get("course_id"))
    if not cid or not run("SELECT id FROM courses WHERE id=%s",(cid,),True)[0]: return fail("Select a valid course.")
    run("INSERT INTO sections(course_id,name) VALUES(%s,%s)",(cid,clean_text(d,"name","Section name",60)),commit=True)
    return jsonify(ok=True),201
@app.put("/api/sections/<int:secid>")
@roles("admin")
def edit_section(secid):
    d=request.get_json() or {}
    sec=run("SELECT id,course_id FROM sections WHERE id=%s",(secid,),True)[0]
    if not sec: return fail("Section not found.",404)
    run("UPDATE sections SET name=%s WHERE id=%s",(clean_text(d,"name","Section name",60),secid),commit=True)
    relabel_students_for_course(sec["course_id"])
    return jsonify(ok=True)
@app.delete("/api/sections/<int:secid>")
@roles("admin")
def delete_section(secid):
    if not run("SELECT id FROM sections WHERE id=%s",(secid,),True)[0]: return fail("Section not found.",404)
    if run("SELECT COUNT(*) n FROM students WHERE section_id=%s",(secid,),True)[0]["n"]:
        return fail("Students are assigned to this section. Move them first.",409)
    if run("SELECT COUNT(*) n FROM classes WHERE section_id=%s",(secid,),True)[0]["n"]:
        return fail("A class is assigned to this section. Delete that assignment first.",409)
    run("DELETE FROM sections WHERE id=%s",(secid,),commit=True)
    return jsonify(ok=True)

@app.get("/api/students/<int:sid>/attendance-history")
@roles("admin")
def student_attendance_history(sid):
    student=run("SELECT id,student_no,full_name,course_section FROM students WHERE id=%s",(sid,),True)[0]
    if not student: return fail("Student not found.",404)
    rows=run("""SELECT a.attendance_date, c.class_code, c.class_name,
        a.time_in, a.time_out, a.status, a.source, a.note
        FROM attendance a JOIN classes c ON c.id=a.class_id
        WHERE a.student_id=%s
        ORDER BY a.attendance_date DESC, a.time_in DESC, c.class_name""",(sid,))[0]
    for row in rows:
        if row.get("attendance_date"):
            row["attendance_date"]=row["attendance_date"].isoformat()
        for key in ("time_in","time_out"):
            if row.get(key): row[key]=row[key].isoformat(sep=" ")
    return jsonify(student=student,history=rows)

@app.get("/api/student/attendance")
@roles("student")
def my_student_attendance():
    """Return recorded history plus inferred absences on scheduled class days."""
    u=current_user(); sid=u.get("student_id")
    if not sid: return fail("This student account is not linked to a student profile. Contact the administrator.",409)
    month=str(request.args.get("month") or "").strip()
    day=str(request.args.get("day") or "").strip()
    if day:
        try: selected_day=date.fromisoformat(day)
        except ValueError: return fail("Day must be in YYYY-MM-DD format.")
        start_day=end_day=selected_day
    elif month:
        if not re.fullmatch(r"\d{4}-\d{2}",month): return fail("Month must be in YYYY-MM format.")
        try:
            y,m=map(int,month.split("-")); start_day=date(y,m,1)
            end_day=date(y+1,1,1)-timedelta(days=1) if m==12 else date(y,m+1,1)-timedelta(days=1)
        except ValueError: return fail("Invalid month.")
    else:
        start_day=today().replace(day=1); end_day=today()
    if end_day>today(): end_day=today()
    recorded=run("""SELECT a.attendance_date,c.class_code,c.class_name,a.time_in,a.time_out,a.status,a.note
        FROM attendance a JOIN classes c ON c.id=a.class_id
        WHERE a.student_id=%s AND a.attendance_date BETWEEN %s AND %s
        ORDER BY a.attendance_date DESC,a.time_in DESC,c.class_name""",(sid,start_day,end_day))[0]
    by_key={}
    for row in recorded:
        key=(row["attendance_date"],row["class_code"],row["class_name"])
        by_key[key]=row
    enrollments=run("""SELECT c.id,c.class_code,c.class_name,c.schedule_days,c.school_start,c.school_end,c.absent_cutoff,e.enrolled_at
        FROM class_enrollments e JOIN classes c ON c.id=e.class_id
        WHERE e.student_id=%s AND e.is_active=1 AND c.is_active=1""",(sid,))[0]
    stamp=now(); now_min=stamp.hour*60+stamp.minute
    day_names=["Mon","Tue","Wed","Thu","Fri","Sat","Sun"]
    for enrollment in enrollments:
        scheduled={x.strip() for x in str(enrollment.get("schedule_days") or "").split(",") if x.strip()}
        if not scheduled: continue
        enrolled_at=enrollment.get("enrolled_at")
        enrolled_day=enrolled_at.date() if isinstance(enrolled_at,datetime) else (enrolled_at or start_day)
        cursor=start_day
        while cursor<=end_day:
            # Today only counts as absent once the class's absent cutoff has passed.
            started_out=(cursor<stamp.date()) or (now_min>minutes_of(enrollment["absent_cutoff"]))
            if cursor>=enrolled_day and day_names[cursor.weekday()] in scheduled and started_out:
                key=(cursor,enrollment["class_code"],enrollment["class_name"])
                if key not in by_key:
                    by_key[key]={"attendance_date":cursor,"class_code":enrollment["class_code"],
                                 "class_name":enrollment["class_name"],"time_in":None,"time_out":None,
                                 "status":"absent","note":"No scan recorded"}
            cursor+=timedelta(days=1)
    rows=list(by_key.values())
    rows.sort(key=lambda r:(r["attendance_date"],r.get("time_in") or datetime.min),reverse=True)
    for row in rows:
        row["attendance_date"]=row["attendance_date"].isoformat()
        for k in ("time_in","time_out"):
            if row.get(k): row[k]=row[k].isoformat(sep=" ")
    me_row=run("SELECT student_no,full_name,year_level,rfid_uid FROM students WHERE id=%s",(sid,),True)[0] or {}
    return jsonify(attendance=rows,
                   student={"full_name":u["full_name"],"student_no":u["username"],"year_level":me_row.get("year_level"),
                            "rfid_assigned":bool(me_row.get("rfid_uid"))},
                   today=student_today(sid,enrollments))

def student_today(sid,enrollments):
    """The student's classes meeting today with their state right now."""
    stamp=now(); today_d=stamp.date(); m=stamp.hour*60+stamp.minute
    recs={r["class_id"]:r for r in run("SELECT class_id,status,time_in FROM attendance WHERE student_id=%s AND attendance_date=%s",(sid,today_d))[0]}
    out=[]
    for c in enrollments:
        if not runs_on(c,today_d) or not class_day_set(c): continue
        s0=minutes_of(c["school_start"]); e0=class_end_min(c); rec=recs.get(c["id"])
        if rec: status=rec["status"]
        elif m>minutes_of(c["absent_cutoff"]): status="absent"
        elif m>=s0: status="pending"
        else: status="upcoming"
        out.append({"class_code":c["class_code"],"class_name":c["class_name"],"start":f"{s0//60:02d}:{s0%60:02d}",
                    "end":f"{e0//60:02d}:{e0%60:02d}","status":status,
                    "time_in":rec["time_in"].strftime("%H:%M") if rec and rec.get("time_in") else None})
    out.sort(key=lambda r:r["start"])
    return out

@app.delete("/api/students/<int:sid>")
@roles("admin")
def delete_student(sid):
    """Permanently remove a student, their portal login, enrollments, and attendance history."""
    d=request.get_json(silent=True) or {}
    require_password(d)
    cn=db(); cur=cn.cursor(dictionary=True)
    try:
        cur.execute("SELECT id,student_no,full_name FROM students WHERE id=%s FOR UPDATE",(sid,))
        target=cur.fetchone()
        if not target:
            cn.rollback(); return fail("Student not found.",404)
        # Remove the linked student portal account first. The FK also uses ON DELETE SET NULL,
        # but deleting explicitly makes the intent clear and supports older schema versions.
        cur.execute("DELETE FROM users WHERE student_id=%s AND role='student'",(sid,))
        cur.execute("DELETE FROM attendance WHERE student_id=%s",(sid,))
        cur.execute("DELETE FROM class_enrollments WHERE student_id=%s",(sid,))
        cur.execute("DELETE FROM students WHERE id=%s",(sid,))
        cn.commit()
        return jsonify(ok=True,message="Student account, profile, enrollments, and attendance history permanently deleted.",
                       student_no=target["student_no"],full_name=target["full_name"])
    except Exception:
        cn.rollback()
        raise
    finally:
        cur.close(); cn.close()

@app.post("/api/students/<int:sid>/active")
@roles("admin")
def set_student_active(sid):
    d=request.get_json() or {}; active=1 if d.get("active") else 0
    run("UPDATE students SET is_active=%s WHERE id=%s",(active,sid),commit=True)
    return jsonify(ok=True)

@app.get("/api/classes")
@roles("admin", "professor")
def classes():
    u = current_user()

    filters=[]
    args=[]
    if u["role"] != "admin":
        filters.append("c.professor_id=%s"); args.append(u["id"])
    if not (u["role"]=="admin" and request.args.get("all")=="1"):
        filters.append("c.is_active=1")
    where = ("WHERE " + " AND ".join(filters)) if filters else "" 
    args=tuple(args)

    rows = run(f"""
        SELECT c.*, u.full_name AS professor_name,
        sc.name AS section_name, co.id AS course_id, co.code AS course_code, co.name AS course_name,
        (SELECT COUNT(*) FROM class_enrollments e
         WHERE e.class_id=c.id AND e.is_active=1) AS student_count
        FROM classes c
        JOIN users u ON u.id=c.professor_id
        LEFT JOIN sections sc ON sc.id=c.section_id
        LEFT JOIN courses co ON co.id=sc.course_id
        {where}
        ORDER BY c.class_name, co.code, sc.name
    """, args)[0]

    # Convert MySQL TIME values into JSON-compatible strings.
    for row in rows:
        for key, value in row.items():
            if isinstance(value, timedelta):
                total_seconds = int(value.total_seconds())
                hours, remainder = divmod(total_seconds, 3600)
                minutes, seconds = divmod(remainder, 60)
                row[key] = f"{hours:02d}:{minutes:02d}:{seconds:02d}"

    return jsonify(classes=rows)

@app.get("/api/catalog")
@roles("admin")
def catalog_list():
    rows=run("""SELECT k.id,k.code,k.name,k.subject,
        (SELECT COUNT(*) FROM classes c WHERE c.catalog_id=k.id) assignment_count
        FROM class_catalog k ORDER BY k.name""")[0]
    return jsonify(catalog=rows)
@app.post("/api/catalog")
@roles("admin")
def add_catalog():
    d=request.get_json() or {}
    run("INSERT INTO class_catalog(code,name,subject) VALUES(%s,%s,%s)",
        (clean_text(d,"code","Class code",50),clean_text(d,"name","Class name",160),str(d.get("subject") or "").strip()[:160]),commit=True)
    return jsonify(ok=True),201
def sync_assignments(where_sql,args):
    """Re-derive class code/name/subject/section on assignments after a rename."""
    run(f"""UPDATE classes c JOIN class_catalog k ON k.id=c.catalog_id
        LEFT JOIN sections sc ON sc.id=c.section_id LEFT JOIN courses co ON co.id=sc.course_id
        SET c.class_name=k.name, c.subject=k.subject,
            c.section=IF(sc.id IS NULL,c.section,sc.name),
            c.class_code=IF(sc.id IS NULL,c.class_code,CONCAT(k.code,'-',co.code,'-',sc.name))
        WHERE {where_sql}""",args,commit=True)
@app.put("/api/catalog/<int:kid>")
@roles("admin")
def edit_catalog(kid):
    d=request.get_json() or {}
    if not run("SELECT id FROM class_catalog WHERE id=%s",(kid,),True)[0]: return fail("Class not found.",404)
    run("UPDATE class_catalog SET code=%s,name=%s,subject=%s WHERE id=%s",
        (clean_text(d,"code","Class code",50),clean_text(d,"name","Class name",160),str(d.get("subject") or "").strip()[:160],kid),commit=True)
    sync_assignments("c.catalog_id=%s",(kid,))
    return jsonify(ok=True)
@app.delete("/api/catalog/<int:kid>")
@roles("admin")
def delete_catalog(kid):
    """Permanently delete a class, all its professor assignments, their enrollments and attendance."""
    d=request.get_json(silent=True) or {}
    require_password(d)
    if not run("SELECT id FROM class_catalog WHERE id=%s",(kid,),True)[0]: return fail("Class not found.",404)
    ids=[r["id"] for r in run("SELECT id FROM classes WHERE catalog_id=%s",(kid,))[0]]
    purge_classes(ids,catalog_id=kid)
    return jsonify(ok=True)

def require_password(d):
    """The signed-in admin must re-enter their own password before a destructive action."""
    pw=str(d.get("password") or "")
    row=run("SELECT password_hash FROM users WHERE id=%s",(current_user()["id"],),True)[0]
    if not pw or not row or not check_password_hash(row["password_hash"],pw):
        raise ApiError("Incorrect password. Nothing was deleted.",403)

def purge_classes(class_ids,catalog_id=None):
    """Delete classes and everything that hangs off them in one transaction (all or nothing)."""
    cn=db(); cur=cn.cursor()
    try:
        for cid in class_ids:
            cur.execute("DELETE FROM attendance WHERE class_id=%s",(cid,))
            cur.execute("DELETE FROM class_enrollments WHERE class_id=%s",(cid,))
            cur.execute("UPDATE devices SET active_class_id=NULL WHERE active_class_id=%s",(cid,))
            cur.execute("DELETE FROM classes WHERE id=%s",(cid,))
        if catalog_id: cur.execute("DELETE FROM class_catalog WHERE id=%s",(catalog_id,))
        cn.commit()
    except Exception:
        cn.rollback(); raise
    finally:
        cur.close(); cn.close()

def clean_schedule(d,cur=None):
    """Validate days/time fields from an assignment request; fall back to cur (existing row) when absent.
    Returns (days, start, grace, cutoff, end) with times as 'HH:MM'."""
    days=clean_days(d["schedule_days"]) if "schedule_days" in d else (cur or {}).get("schedule_days","")
    if not days: raise ApiError("Select at least one class day.")
    def hhmm(key,default,required=False):
        v=d.get(key) if key in d else (cur or {}).get(key)
        if v in (None,""):
            if required: raise ApiError("Enter the class end time.")
            v=default
        if isinstance(v,timedelta):
            mins=int(v.total_seconds())//60; v=f"{mins//60:02d}:{mins%60:02d}"
        v=str(v)[:5]
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d",v): raise ApiError("Enter valid start, cutoff and end times.")
        return v
    start=hhmm("school_start","08:00"); cutoff=hhmm("absent_cutoff","09:00"); end=hhmm("school_end",None,required=True)
    if cutoff<=start: raise ApiError("The absent cutoff must be later than the start time.")
    if end<=start: raise ApiError("The class end time must be later than the start time.")
    if cutoff>end: raise ApiError("The absent cutoff cannot be later than the class end time.")
    try: grace=int(d.get("late_grace_minutes",(cur or {}).get("late_grace_minutes",0)))
    except (TypeError,ValueError): raise ApiError("Grace minutes must be a whole number.")
    if grace<0: raise ApiError("Grace minutes cannot be negative.")
    return days,start,grace,cutoff,end
def assignment_refs(d,kid,cid=None):
    prof=to_int(d.get("professor_id"))
    if not prof or not run("SELECT id FROM users WHERE id=%s AND role='professor' AND is_active=1",(prof,),True)[0]:
        raise ApiError("Select a valid professor.")
    sec=to_int(d.get("section_id"))
    if not sec: raise ApiError("Select a section.")
    row=run("""SELECT sc.id,sc.name,co.code course_code FROM sections sc JOIN courses co ON co.id=sc.course_id
        WHERE sc.id=%s""",(sec,),True)[0]
    if not row: raise ApiError("That section does not exist.")
    dup=run("SELECT id FROM classes WHERE catalog_id=%s AND section_id=%s"+(" AND id<>%s" if cid else ""),
            (kid,sec)+((cid,) if cid else ()),True)[0]
    if dup: raise ApiError("This class is already assigned to that section.",409)
    return prof,row

@app.post("/api/classes")
@roles("admin")
def add_class():
    """Assign a professor to a class for one existing section, with days and time."""
    d=request.get_json() or {}; kid=to_int(d.get("catalog_id"))
    cat=run("SELECT * FROM class_catalog WHERE id=%s",(kid,),True)[0] if kid else None
    if not cat: return fail("Select a valid class.",404)
    prof,sec=assignment_refs(d,kid)
    days,start,grace,cutoff,end=clean_schedule(d)
    run("""INSERT INTO classes(catalog_id,class_code,class_name,subject,section,section_id,schedule_days,
        professor_id,school_start,school_end,late_grace_minutes,absent_cutoff) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (kid,f"{cat['code']}-{sec['course_code']}-{sec['name']}",cat["name"],cat["subject"],sec["name"],sec["id"],
         days,prof,start,end,grace,cutoff),commit=True)
    return jsonify(ok=True),201

@app.put("/api/classes/<int:cid>")
@roles("admin")
def edit_class(cid):
    """Change an assignment's professor, section, days or time."""
    d=request.get_json() or {}
    cur=run("SELECT * FROM classes WHERE id=%s",(cid,),True)[0]
    if not cur: return fail("Class not found.",404)
    kid=cur["catalog_id"]; cat=run("SELECT * FROM class_catalog WHERE id=%s",(kid,),True)[0]
    prof=to_int(d.get("professor_id")) or cur["professor_id"]
    if not run("SELECT id FROM users WHERE id=%s AND role='professor'",(prof,),True)[0]: return fail("Select a valid professor.")
    days,start,grace,cutoff,end=clean_schedule(d,cur)
    code,sect,secid=cur["class_code"],cur["section"],cur["section_id"]
    new_sec=to_int(d.get("section_id"))
    if new_sec and new_sec!=cur["section_id"]:
        _,row=assignment_refs({**d,"professor_id":prof},kid,cid)
        secid,sect,code=row["id"],row["name"],f"{cat['code']}-{row['course_code']}-{row['name']}"
    elif cur["section_id"] and "section_id" in d and not new_sec: return fail("Select a section.")
    run("""UPDATE classes SET class_code=%s,section=%s,section_id=%s,schedule_days=%s,professor_id=%s,
        school_start=%s,school_end=%s,late_grace_minutes=%s,absent_cutoff=%s WHERE id=%s""",
        (code,sect,secid,days,prof,start,end,grace,cutoff,cid),commit=True)
    return jsonify(ok=True)

@app.delete("/api/classes/<int:cid>")
@roles("admin")
def delete_class(cid):
    """Permanently delete one assignment with its enrollments and attendance. Needs the admin's password."""
    d=request.get_json(silent=True) or {}
    require_password(d)
    if not run("SELECT id FROM classes WHERE id=%s",(cid,),True)[0]: return fail("Class not found.",404)
    purge_classes([cid])
    return jsonify(ok=True)

@app.post("/api/classes/<int:cid>/active-status")
@roles("admin")
def set_class_active(cid):
    d=request.get_json() or {}; active=1 if d.get("active") else 0
    run("UPDATE classes SET is_active=%s WHERE id=%s",(active,cid),commit=True)
    if not active:
        run("UPDATE devices SET active_class_id=NULL WHERE active_class_id=%s",(cid,),commit=True)
    return jsonify(ok=True)

@app.post("/api/classes/<int:cid>/active")
@roles("admin","professor")
def set_active_class(cid):
    u=current_user(); allowed,c=owns_class(cid,u)
    if not allowed: return fail("Class not found or not assigned to you.",404)
    # The single reader follows the class selected by the current professor.
    device=run("SELECT id FROM devices WHERE is_active=1 ORDER BY id LIMIT 1",one=True)[0]
    if not device: return fail("No active reader device is registered by the administrator.",409)
    run("UPDATE devices SET active_class_id=%s WHERE id=%s",(cid,device["id"]),commit=True)
    session["active_class_id"]=cid
    return jsonify(ok=True,active_class_id=cid)
@app.get("/api/classes/<int:cid>/students")
@roles("admin","professor")
def class_students(cid):
    ok,c=owns_class(cid,current_user())
    if not ok: return fail("Class not found.",404)
    rows=run("""SELECT s.id,s.student_no,s.full_name,s.year_level,s.course_section,s.rfid_uid
        FROM class_enrollments e JOIN students s ON s.id=e.student_id
        WHERE e.class_id=%s AND e.is_active=1 AND s.is_active=1 ORDER BY s.full_name""",(cid,))[0]
    return jsonify(students=rows)
@app.post("/api/classes/<int:cid>/enroll")
@roles("admin","professor")
def enroll(cid):
    ok,c=owns_class(cid,current_user())
    if not ok: return fail("Class not found or not assigned to you.",404)
    if not c.get("is_active", 1): return fail("Archived classes cannot accept new students.",409)
    sid=(request.get_json() or {}).get("student_id")
    if not sid: return fail("Select a student to add to this class.")
    student=run("SELECT id,is_active FROM students WHERE id=%s",(sid,),True)[0]
    if not student or not student["is_active"]:
        return fail("Student not found or inactive. Only active students can be enrolled.",404)
    run("""INSERT INTO class_enrollments(class_id,student_id,is_active) VALUES(%s,%s,1)
        ON DUPLICATE KEY UPDATE is_active=1""",(cid,sid),commit=True)
    return jsonify(ok=True),201
ROSTER_ID=("idno","idnumber","id","studentid","studentno","studentnumber","idnum","schoolid")
ROSTER_NAME=("names","name","fullname","studentname","studentnames","fullnames")
ROSTER_YEAR=("yrlevel","yearlevel","yr","year","level","yrlvl","yearlvl","yearandlevel")
def _norm(x): return re.sub(r"[^a-z0-9]","",str(x if x is not None else "").strip().lower())
def _cell(v):
    """Excel hands back numbers as floats (2026001.0) and dates as objects; make them plain text."""
    if v is None: return ""
    if isinstance(v,float) and v.is_integer(): v=int(v)
    return str(v).strip()
def parse_roster(matrix,limit=1000):
    """Read IDNO | Names | YrLevel rows from a CSV/Excel matrix.
    Returns (rows, info) where rows are (id, name, year) and info counts skipped lines. Raises ValueError with a user message."""
    matrix=[[_cell(c) for c in row] for row in matrix if row and any(_cell(c) for c in row)]
    if not matrix: raise ValueError("The file is empty.")
    head=None; idc=namec=yearc=None
    for i,row in enumerate(matrix[:10]):
        keys=[_norm(c) for c in row]
        ic=next((keys.index(k) for k in ROSTER_ID if k in keys),None)
        nc=next((keys.index(k) for k in ROSTER_NAME if k in keys),None)
        if ic is not None and nc is not None:
            head=i; idc,namec=ic,nc
            yearc=next((keys.index(k) for k in ROSTER_YEAR if k in keys),None); break
    if head is None:
        # No header row: accept three plain columns in the order ID | Name | Year level.
        if len(matrix[0])>=2: head=-1; idc,namec,yearc=0,1,(2 if len(matrix[0])>=3 else None)
        else: raise ValueError("Missing columns. Use these headers: IDNO | Names | YrLevel.")
    rows=[]; seen=set(); info={"blank":0,"duplicate":0,"too_long":0}
    for row in matrix[head+1:]:
        get=lambda i: row[i].strip() if i is not None and i<len(row) else ""
        sno,name,year=get(idc),get(namec),get(yearc)
        if not sno or not name: info["blank"]+=1; continue
        if sno in seen: info["duplicate"]+=1; continue
        if len(sno)>50 or len(name)>160: info["too_long"]+=1; continue
        seen.add(sno); rows.append((sno,name,year[:40]))
        if len(rows)>limit: raise ValueError(f"That file has more than {limit} students. Split it into smaller files.")
    if not rows: raise ValueError("No valid student rows were found. Each row needs an ID number and a name.")
    return rows,info
def read_roster_file(file):
    fname=(file.filename or "").lower()
    if fname.endswith(".csv") or fname.endswith(".txt"):
        raw=file.read()
        try: text=raw.decode("utf-8-sig")
        except UnicodeDecodeError: text=raw.decode("cp1252",errors="replace")
        try: dialect=csv.Sniffer().sniff(text[:4096],delimiters=",;\t|")
        except csv.Error: dialect=csv.excel
        return list(csv.reader(io.StringIO(text),dialect))
    if fname.endswith(".xlsx"):
        from openpyxl import load_workbook
        wb=load_workbook(io.BytesIO(file.read()),read_only=True,data_only=True)
        try: return [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
        finally: wb.close()
    raise ValueError("Only .csv and .xlsx files are supported.")

@app.post("/api/classes/<int:cid>/import-students")
@roles("admin","professor")
def import_class_students(cid):
    """Add students from a CSV/Excel roster (IDNO | Names | YrLevel) and enroll them in this class."""
    ok,cls=owns_class(cid,current_user())
    if not ok: return fail("Class not found or not assigned to you.",403)
    if not cls.get("is_active",1): return fail("Archived classes cannot accept new students.",409)
    file=request.files.get("file")
    if not file or not file.filename: return fail("Choose a CSV or Excel (.xlsx) roster file.")
    try: parsed,info=parse_roster(read_roster_file(file))
    except ValueError as e: return fail(str(e))
    except Exception: return fail("Could not read that file. Save it as CSV or Excel .xlsx and try again.")
    cn=db(); cur=cn.cursor(dictionary=True); added=enrolled=already=inactive=0; mismatched=[]
    try:
        for sno,name,year in parsed:
            cur.execute("SELECT id,full_name,year_level,is_active FROM students WHERE student_no=%s FOR UPDATE",(sno,)); stu=cur.fetchone()
            if stu:
                if not stu["is_active"]: inactive+=1; continue
                sid=stu["id"]
                # Never overwrite an existing profile from a file; only fill in a missing year level.
                if year and not stu["year_level"]: cur.execute("UPDATE students SET year_level=%s WHERE id=%s",(year,sid))
                if str(stu["full_name"]).strip().casefold()!=name.casefold() and len(mismatched)<5: mismatched.append(sno)
            else:
                cur.execute("INSERT INTO students(student_no,full_name,year_level,course_section) VALUES(%s,%s,%s,%s)",
                            (sno,name,year or None,str(cls.get("section") or "")))
                sid=cur.lastrowid; added+=1
            cur.execute("SELECT is_active FROM class_enrollments WHERE class_id=%s AND student_id=%s",(cid,sid)); prior=cur.fetchone()
            cur.execute("INSERT INTO class_enrollments(class_id,student_id,is_active) VALUES(%s,%s,1) ON DUPLICATE KEY UPDATE is_active=1",(cid,sid))
            if prior and prior["is_active"]: already+=1
            else: enrolled+=1
        cn.commit()
    except Exception:
        cn.rollback(); raise
    finally:
        cur.close(); cn.close()
    return jsonify(ok=True,added=added,enrolled=enrolled,already_enrolled=already,
                   skipped=info["blank"]+info["duplicate"]+info["too_long"]+inactive,total=len(parsed),
                   name_differs=mismatched,inactive=inactive)

@app.post("/api/classes/<int:cid>/new-student")
@roles("admin","professor")
def add_student_to_class(cid):
    """Instructor adds one student (IDNO, Name, YrLevel) and enrolls them. The RFID card is assigned later by the admin."""
    ok,cls=owns_class(cid,current_user())
    if not ok: return fail("Class not found or not assigned to you.",403)
    d=request.get_json(silent=True) or {}
    sno=str(d.get("student_no") or "").strip()[:50]; name=str(d.get("full_name") or "").strip()[:160]
    year=str(d.get("year_level") or "").strip()[:40]
    if not sno or not name: return fail("Enter the student's ID number and full name.")
    stu=run("SELECT id,full_name,is_active FROM students WHERE student_no=%s",(sno,),True)[0]
    created=False
    if stu:
        if not stu["is_active"]: return fail("That student profile is inactive. Ask the administrator.",409)
        if str(stu["full_name"]).strip().casefold()!=name.casefold():
            return fail("That ID number is already registered under a different name.",409)
        sid=stu["id"]
        if year: run("UPDATE students SET year_level=%s WHERE id=%s AND (year_level IS NULL OR year_level='')",(year,sid),commit=True)
    else:
        _,sid,_=run("INSERT INTO students(student_no,full_name,year_level,course_section) VALUES(%s,%s,%s,%s)",
                    (sno,name,year or None,str(cls.get("section") or "")),commit=True); created=True
    run("INSERT INTO class_enrollments(class_id,student_id,is_active) VALUES(%s,%s,1) ON DUPLICATE KEY UPDATE is_active=1",(cid,sid),commit=True)
    return jsonify(ok=True,created=created),201

@app.get("/api/roster-template.xlsx")
@roles("admin","professor")
def roster_template():
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    wb=Workbook(); ws=wb.active; ws.title="Roster"
    ws.append(["IDNO","Names","YrLevel"])
    for c in ws[1]:
        c.font=Font(name="Arial",bold=True,color="FFFFFF"); c.fill=PatternFill("solid",fgColor="263B65"); c.alignment=Alignment(horizontal="center")
    ws.append(["2026-0001","Dela Cruz, Juan","1st Year"])
    ws.append(["2026-0002","Santos, Maria","2nd Year"])
    for col,w in zip("ABC",(18,34,14)): ws.column_dimensions[col].width=w
    ws["E1"]="Replace the two example rows with your students. Keep the headers: IDNO | Names | YrLevel."
    ws["E1"].font=Font(name="Arial",italic=True,color="6B778C")
    out=io.BytesIO(); wb.save(out); out.seek(0)
    return send_file(out,mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                     as_attachment=True,download_name="Attendify_roster_template.xlsx")

@app.delete("/api/classes/<int:cid>/enroll/<int:sid>")
@roles("admin","professor")
def unenroll(cid,sid):
    ok,c=owns_class(cid,current_user())
    if not ok: return fail("Class not found.",404)
    run("UPDATE class_enrollments SET is_active=0 WHERE class_id=%s AND student_id=%s",(cid,sid),commit=True)
    return jsonify(ok=True)

def record_scan(uid,cid,stamp=None,event_id=None,source="wifi"):
    uid=uid_clean(uid)
    if not uid: return None,("Missing RFID UID.",400)
    cls=run("SELECT * FROM classes WHERE id=%s AND is_active=1",(cid,),True)[0]
    if not cls: return None,("No active class selected.",409)
    student=run("""SELECT s.id,s.student_no,s.full_name,s.course_section FROM students s
        JOIN class_enrollments e ON e.student_id=s.id
        WHERE s.rfid_uid=%s AND s.is_active=1 AND e.class_id=%s AND e.is_active=1""",(uid,cid),True)[0]
    if not student: return None,("Unregistered RFID or student is not enrolled in this class.",404)
    moment=parse_moment(stamp)
    day=moment.date(); status=status_at(moment,cls)
    info={"id":cls["id"],"code":cls["class_code"],"name":cls["class_name"]}
    old=run("SELECT * FROM attendance WHERE student_id=%s AND class_id=%s AND attendance_date=%s",
            (student["id"],cid,day),True)[0]
    if old:
        if old["status"]=="absent" and old["source"]=="system" and not old["time_in"]:
            run("UPDATE attendance SET time_in=%s,status=%s,source=%s,event_id=COALESCE(event_id,%s) WHERE id=%s",
                (moment.replace(tzinfo=None),status,source,event_id,old["id"]),commit=True)
            return {"ok":True,"duplicate":False,"student":student,"status":status,"class":info},None
        return {"ok":True,"duplicate":True,"student":student,"status":old["status"],"class":info},None
    run("""INSERT INTO attendance(student_id,class_id,attendance_date,time_in,status,source,event_id)
        VALUES(%s,%s,%s,%s,%s,%s,%s)""",
        (student["id"],cid,day,moment.replace(tzinfo=None),status,source,event_id),commit=True)
    return {"ok":True,"duplicate":False,"student":student,"status":status,"class":info},None

def to_int(v):
    try: return int(v)
    except (TypeError, ValueError): return None

@app.post("/api/attendance/scan")
def device_scan():
    """Reader tap. With no class_id the server picks the class from the schedule: the class this student is
    enrolled in that is in session at the tap time (so queued offline taps are filed correctly when they sync)."""
    if not device_ok(): return fail("Unauthorized device.",401)
    d=request.get_json(silent=True) or {}
    event_id=d.get("event_id") or d.get("eventId")
    cid=to_int(d.get("class_id"))
    if not cid:
        uid=uid_clean(d.get("uid"))
        if not uid: return fail("Missing RFID UID.")
        stu=run("SELECT id FROM students WHERE rfid_uid=%s AND is_active=1",(uid,),True)[0]
        if not stu: return jsonify(error="Unregistered RFID card.",reason="unregistered"),404
        cls=resolve_class_for_student(stu["id"],parse_moment(d.get("timestamp")))
        if not cls: return jsonify(error="No class is scheduled for this student right now.",reason="no_class"),409
        cid=cls["id"]
    result,err=record_scan(d.get("uid"),cid,d.get("timestamp"),event_id,"wifi")
    return fail(*err) if err else jsonify(result)
@app.post("/api/attendance/manual-scan")
@roles("admin","professor")
def manual_scan():
    d=request.get_json(silent=True) or {}; cid=to_int(d.get("class_id"))
    ok,c=owns_class(cid,current_user())
    if not ok: return fail("Class is not assigned to you.",403)
    source=d.get("source") if d.get("source") in ("usb","keyboard","offline") else "offline"
    event_id=d.get("event_id") or d.get("eventId")
    result,err=record_scan(d.get("uid"),cid,d.get("timestamp"),event_id,source)
    return fail(*err) if err else jsonify(result)

# ---------- RFID card registration (assign a UID to a student) ----------
REG={"until":0.0,"uid":None}; REG_LOCK=threading.Lock()

@app.get("/api/device/mode")
def device_mode():
    """Polled by the reader about once a second. Each call is its heartbeat; it may also report its health."""
    if not device_ok(): return fail("Unauthorized device.",401)
    with REG_LOCK: registering=pytime.time()<REG["until"]
    row=run("SELECT id,active_class_id FROM devices WHERE is_active=1 ORDER BY id LIMIT 1",one=True)[0]
    if row:
        run("""UPDATE devices SET last_seen_at=%s,last_ip=%s,wifi_rssi=%s,queued_scans=%s,firmware=%s WHERE id=%s""",
            (now().replace(tzinfo=None),(request.remote_addr or "")[:45],to_int(request.args.get("rssi")),
             to_int(request.args.get("q")),(request.args.get("fw") or "")[:40] or None,row["id"]),commit=True)
    return jsonify(mode="registration" if registering else "attendance",
                   class_id=(row or {}).get("active_class_id"),epoch=int(pytime.time()))

def sessions_now(user=None):
    """Classes whose session is running right now (for the dashboard and the reader status)."""
    moment=now()
    where="c.is_active=1"; args=()
    if user and user["role"]!="admin": where+=" AND c.professor_id=%s"; args=(user["id"],)
    rows=run(f"""SELECT c.*,u.full_name professor_name FROM classes c JOIN users u ON u.id=c.professor_id
        WHERE {where}""",args)[0]
    out=[]
    for c in rows:
        ph=class_phase(c,moment)
        if ph: out.append({"id":c["id"],"class_code":c["class_code"],"class_name":c["class_name"],
            "professor_name":c["professor_name"],"start":hhmm_of(c["school_start"]),"end":hhmm_of(c["school_end"]) if c.get("school_end") is not None else hhmm_of(c["absent_cutoff"]),
            "phase":ph})
    return out

@app.get("/api/device/status")
@roles("admin","professor")
def device_status():
    """Live reader state. 'online' means the reader checked in within the last few seconds."""
    row=run("""SELECT device_name,last_seen_at,is_active,last_ip,wifi_rssi,queued_scans,firmware
        FROM devices ORDER BY id LIMIT 1""",one=True)[0]
    if not row or not row["is_active"]:
        return jsonify(registered=False,online=False,device_name=None,last_seen_at=None,server_time=now().isoformat())
    seen=row.get("last_seen_at"); age=None
    if seen: age=max(0,(now().replace(tzinfo=None)-seen).total_seconds())
    return jsonify(registered=True,online=bool(seen and age<=DEVICE_ONLINE_SECONDS),device_name=row["device_name"],
        last_seen_at=seen.isoformat(sep=" ") if seen else None,seconds_since_seen=int(age) if age is not None else None,
        ip=row.get("last_ip"),wifi_rssi=row.get("wifi_rssi"),queued_scans=row.get("queued_scans"),firmware=row.get("firmware"),
        in_session=sessions_now(current_user()),server_time=now().isoformat())

@app.get("/api/device/schedule")
def device_schedule():
    """Weekly timetable for the reader, one plain-text line per class session: weekday|startMin|endMin|classId|name.
    The reader uses it only to tell whether a class is in session; the server still decides which class a tap belongs to."""
    if not device_ok(): return fail("Unauthorized device.",401)
    rows=run("SELECT id,class_name,schedule_days,school_start,school_end,absent_cutoff FROM classes WHERE is_active=1")[0]
    lines=[f"E|{EARLY_MINUTES}"]
    for c in rows:
        days=class_day_set(c) or set(DAYS)
        name=re.sub(r"[|\r\n]"," ",str(c["class_name"]))[:28]
        for i,dname in enumerate(DAYS):
            if dname in days: lines.append(f"{i}|{minutes_of(c['school_start'])}|{class_end_min(c)}|{c['id']}|{name}")
    return Response("\n".join(lines[:121])+"\n",mimetype="text/plain")

@app.get("/api/schedule/today")
@roles("admin","professor")
def schedule_today():
    """Today's class sessions with their state, for the dashboard timetable."""
    u=current_user(); moment=now(); m=moment.hour*60+moment.minute
    where="c.is_active=1"; args=()
    if u["role"]!="admin": where+=" AND c.professor_id=%s"; args=(u["id"],)
    rows=run(f"""SELECT c.*,usr.full_name professor_name,
        (SELECT COUNT(*) FROM class_enrollments e WHERE e.class_id=c.id AND e.is_active=1) student_count
        FROM classes c JOIN users usr ON usr.id=c.professor_id WHERE {where}""",args)[0]
    out=[]
    for c in rows:
        if not runs_on(c,moment.date()): continue
        s0=minutes_of(c["school_start"]); e0=class_end_min(c)
        state="live" if s0<=m<e0 else ("upcoming" if m<s0 else "done")
        out.append({"id":c["id"],"class_code":c["class_code"],"class_name":c["class_name"],"professor_name":c["professor_name"],
            "start":hhmm_of(c["school_start"]),"end":f"{e0//60:02d}:{e0%60:02d}","state":state,"student_count":c["student_count"]})
    out.sort(key=lambda r:(r["start"],r["class_name"]))
    return jsonify(date=moment.date().isoformat(),weekday=DAYS[(moment.weekday()+1)%7],sessions=out)
@app.post("/api/rfid/registration/scan")
def registration_scan():
    if not device_ok(): return fail("Unauthorized device.",401)
    uid=uid_clean((request.get_json(silent=True) or {}).get("uid"))
    if not uid: return fail("Missing RFID UID.")
    with REG_LOCK:
        if pytime.time()>=REG["until"]: return fail("Registration mode is not active.",409)
        REG["uid"]=uid; REG["until"]=0.0
    return jsonify(ok=True)
@app.post("/api/rfid/registration/start")
@roles("admin")
def registration_start():
    with REG_LOCK: REG["uid"]=None; REG["until"]=pytime.time()+60
    return jsonify(ok=True,seconds=60)
@app.post("/api/rfid/registration/cancel")
@roles("admin")
def registration_cancel():
    with REG_LOCK: REG["until"]=0.0; REG["uid"]=None
    return jsonify(ok=True)
@app.get("/api/rfid/registration/poll")
@roles("admin")
def registration_poll():
    with REG_LOCK:
        uid=REG["uid"]; REG["uid"]=None
        active=pytime.time()<REG["until"]
    return jsonify(uid=uid,active=active)
@app.get("/api/rfid/lookup")
@roles("admin")
def rfid_lookup():
    uid=uid_clean(request.args.get("uid"))
    if not uid: return fail("Missing RFID UID.")
    s=run("SELECT id,student_no,full_name FROM students WHERE rfid_uid=%s",(uid,),True)[0]
    return jsonify(uid=uid,student=s)

@app.get("/api/attendance")
@roles("admin","professor")
def attendance():
    u=current_user(); cid=request.args.get("class_id",type=int); day=request.args.get("date",today().isoformat())
    ok,c=owns_class(cid,u)
    if not ok: return fail("Select a class you are allowed to view.",403)
    rows=run("""SELECT s.id AS student_id,s.student_no,s.full_name,s.course_section,a.time_in,a.time_out,
        COALESCE(a.status,'absent') status,a.note
        FROM class_enrollments e JOIN students s ON s.id=e.student_id
        LEFT JOIN attendance a ON a.student_id=s.id AND a.class_id=e.class_id AND a.attendance_date=%s
        WHERE e.class_id=%s AND e.is_active=1 AND s.is_active=1 ORDER BY s.full_name""",(day,cid))[0]
    for r in rows:
        for k in ("time_in","time_out"):
            if r.get(k): r[k]=r[k].isoformat()  # naive local time, no timezone shift
    return jsonify(date=day,attendance=rows)
@app.put("/api/attendance/status")
@roles("admin","professor")
def update_status():
    """Manually set a student's status for a day (used for Excuse / Remove excuse)."""
    d=request.get_json() or {}; cid=to_int(d.get("class_id")); sid=to_int(d.get("student_id"))
    ok,c=owns_class(cid,current_user())
    if not ok: return fail("Class not found.",403)
    if d.get("status") not in ("on_time","late","absent","excused"): return fail("Invalid status.")
    try: day=date.fromisoformat(str(d.get("date") or today().isoformat())[:10])
    except ValueError: return fail("Invalid date.")
    if day>today(): return fail("You cannot change attendance for a future date.")
    if not sid or not run("SELECT 1 x FROM class_enrollments WHERE class_id=%s AND student_id=%s AND is_active=1",(cid,sid),True)[0]:
        return fail("That student is not enrolled in this class.",404)
    note=str(d.get("note") or "").strip()[:500]
    if d["status"]=="absent":
        # "Absent" is the default when there is no record, so undoing an excuse just removes the manual record.
        # (A record with a scan time is kept and set to absent.)
        old=run("SELECT id,time_in FROM attendance WHERE student_id=%s AND class_id=%s AND attendance_date=%s",(sid,cid,day),True)[0]
        if not old: return jsonify(ok=True)
        if not old["time_in"]:
            run("DELETE FROM attendance WHERE id=%s",(old["id"],),commit=True)
            return jsonify(ok=True)
    run("""INSERT INTO attendance(student_id,class_id,attendance_date,status,source,note)
        VALUES(%s,%s,%s,%s,'manual',%s)
        ON DUPLICATE KEY UPDATE status=VALUES(status),source='manual',note=VALUES(note)""",
        (sid,cid,day,d["status"],note),commit=True)
    return jsonify(ok=True)
def build_attendance_workbook(cls,prof_name,students,records,dates,today_d,now_min,start_day,end_day):
    """Attendance sheet: one row per student, one column per class date.
    P present, L late, E excused (no fill); A absent (red fill). Pure function so it can be tested without a database."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    F=lambda **k: Font(name="Arial",size=k.pop("size",10),**k)
    head_fill=PatternFill("solid",fgColor="263B65"); red=PatternFill("solid",fgColor="E53935")
    thin=Side(style="thin",color="BFC7D9"); box=Border(left=thin,right=thin,top=thin,bottom=thin)
    wb=Workbook(); ws=wb.active; ws.title="Attendance Sheet"
    first_date_col=5; last_date_col=first_date_col+max(len(dates),1)-1
    total_cols=last_date_col+4
    ws.merge_cells(start_row=1,start_column=1,end_row=1,end_column=total_cols)
    ws["A1"]=f"{cls['class_code']} — {cls['class_name']}"; ws["A1"].font=F(bold=True,size=14); ws["A1"].alignment=Alignment(horizontal="left")
    ws.merge_cells(start_row=2,start_column=1,end_row=2,end_column=total_cols)
    ws["A2"]=f"Instructor: {prof_name}    Section: {cls.get('section') or '—'}    Period: {start_day.isoformat()} to {end_day.isoformat()}"; ws["A2"].font=F(color="444444")
    ws.merge_cells(start_row=3,start_column=1,end_row=3,end_column=total_cols)
    ws["A3"]="P = present   L = late   E = excused   A = absent (red)   blank = no class yet"; ws["A3"].font=F(italic=True,color="6B778C")
    hdr=["No.","ID NO.","Names","YrLevel"]
    for i,t in enumerate(hdr,1): ws.cell(row=5,column=i,value=t)
    for j,d in enumerate(dates):
        c=ws.cell(row=5,column=first_date_col+j,value=d); c.number_format="ddd mm/dd"
    for k,t in enumerate(["Present","Late","Excused","Absent"]):
        ws.cell(row=5,column=last_date_col+1+k,value=t)
    for col in range(1,total_cols+1):
        c=ws.cell(row=5,column=col); c.font=F(bold=True,color="FFFFFF"); c.fill=head_fill; c.border=box
        c.alignment=Alignment(horizontal="center",vertical="center",wrap_text=True)
    letter=lambda i:get_column_letter(i)
    code={"on_time":"P","late":"L","excused":"E","absent":"A"}
    for n,st in enumerate(students,1):
        r=5+n
        vals=[n,st["student_no"],st["full_name"],st.get("year_level") or ""]
        for i,v in enumerate(vals,1):
            c=ws.cell(row=r,column=i,value=v); c.font=F(); c.border=box
            if i in (1,2,4): c.alignment=Alignment(horizontal="center")
        enrolled=st.get("enrolled_day")
        for j,d in enumerate(dates):
            rec=records.get((st["id"],d)); mark=""
            if rec: mark=code.get(rec["status"],"")
            elif (enrolled is None or d>=enrolled) and (d<today_d or (d==today_d and now_min>minutes_of(cls["absent_cutoff"]))):
                mark="A"
            c=ws.cell(row=r,column=first_date_col+j,value=mark or None); c.border=box
            c.alignment=Alignment(horizontal="center"); c.font=F(bold=(mark=="A"),color=("FFFFFF" if mark=="A" else "000000"))
            if mark=="A": c.fill=red
        rng=f"{letter(first_date_col)}{r}:{letter(last_date_col)}{r}"
        for k,mk in enumerate(["P","L","E","A"]):
            c=ws.cell(row=r,column=last_date_col+1+k,value=f'=COUNTIF({rng},"{mk}")'); c.font=F(); c.border=box; c.alignment=Alignment(horizontal="center")
    ws.column_dimensions["A"].width=6; ws.column_dimensions["B"].width=16; ws.column_dimensions["C"].width=32; ws.column_dimensions["D"].width=12
    for j in range(len(dates)): ws.column_dimensions[letter(first_date_col+j)].width=9
    for k in range(4): ws.column_dimensions[letter(last_date_col+1+k)].width=9
    ws.row_dimensions[5].height=30
    ws.freeze_panes=ws.cell(row=6,column=first_date_col)
    ws.page_setup.orientation="landscape"; ws.page_setup.fitToWidth=1; ws.page_setup.fitToHeight=0
    ws.sheet_properties.pageSetUpPr.fitToPage=True
    det=wb.create_sheet("Details")
    for i,t in enumerate(["Date","ID NO.","Names","Status","Time In","Remarks"],1):
        c=det.cell(row=1,column=i,value=t); c.font=F(bold=True,color="FFFFFF"); c.fill=head_fill; c.alignment=Alignment(horizontal="center")
    r=2
    for d in dates:
        for st in students:
            rec=records.get((st["id"],d)); mark=code.get(rec["status"]) if rec else None
            if not rec:
                enrolled=st.get("enrolled_day")
                if (enrolled is None or d>=enrolled) and (d<today_d or (d==today_d and now_min>minutes_of(cls["absent_cutoff"]))): mark="A"
            if not mark: continue
            status={"P":"Present","L":"Late","E":"Excused","A":"Absent"}[mark]
            row=[d,st["student_no"],st["full_name"],status,
                 rec["time_in"].strftime("%H:%M:%S") if rec and rec.get("time_in") else "",(rec or {}).get("note") or ""]
            for i,v in enumerate(row,1):
                c=det.cell(row=r,column=i,value=v); c.font=F(color=("FFFFFF" if mark=="A" else "000000"))
                if i==1: c.number_format="yyyy-mm-dd"
                if mark=="A": c.fill=red
            r+=1
    for col,w in zip("ABCDEF",(12,16,32,12,12,36)): det.column_dimensions[col].width=w
    det.freeze_panes="A2"
    return wb

@app.get("/api/attendance/export.xlsx")
@roles("admin","professor")
def export_attendance_xlsx():
    """Download the attendance sheet for a class. ?from=YYYY-MM-DD&to=YYYY-MM-DD (or ?date= for a single day)."""
    cid=request.args.get("class_id",type=int)
    ok,cls=owns_class(cid,current_user())
    if not ok: return fail("Class not found or not assigned to you.",403)
    try:
        if request.args.get("date"): start_day=end_day=date.fromisoformat(request.args["date"])
        else:
            end_day=date.fromisoformat(request.args["to"]) if request.args.get("to") else today()
            start_day=date.fromisoformat(request.args["from"]) if request.args.get("from") else end_day.replace(day=1)
    except ValueError: return fail("Invalid date.")
    if end_day>today(): end_day=today()
    if start_day>end_day: return fail("The start date must be on or before the end date.")
    if (end_day-start_day).days>120: return fail("Choose a period of 120 days or less.")
    students=run("""SELECT s.id,s.student_no,s.full_name,s.year_level,e.enrolled_at FROM class_enrollments e
        JOIN students s ON s.id=e.student_id WHERE e.class_id=%s AND e.is_active=1 AND s.is_active=1
        ORDER BY s.full_name""",(cid,))[0]
    for st in students:
        ea=st.pop("enrolled_at",None); st["enrolled_day"]=ea.date() if isinstance(ea,datetime) else ea
    recs=run("SELECT student_id,attendance_date,status,time_in,note FROM attendance WHERE class_id=%s AND attendance_date BETWEEN %s AND %s",
             (cid,start_day,end_day))[0]
    records={(r["student_id"],r["attendance_date"]):r for r in recs}
    dates=set(r["attendance_date"] for r in recs)
    if class_day_set(cls):
        d=start_day
        while d<=end_day:
            if runs_on(cls,d): dates.add(d)
            d+=timedelta(days=1)
    dates=sorted(dates)
    prof=run("SELECT full_name FROM users WHERE id=%s",(cls["professor_id"],),True)[0] or {}
    stamp=now()
    wb=build_attendance_workbook(cls,prof.get("full_name",""),students,records,dates,stamp.date(),stamp.hour*60+stamp.minute,start_day,end_day)
    wb.calculation.fullCalcOnLoad=True
    out=io.BytesIO(); wb.save(out); out.seek(0)
    safe=re.sub(r"[^A-Za-z0-9_-]+","_",str(cls["class_code"]))
    name=f"Attendify_{safe}_{start_day.isoformat()}" + ("" if start_day==end_day else f"_to_{end_day.isoformat()}") + ".xlsx"
    return send_file(out,mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",as_attachment=True,download_name=name)

@app.get("/api/stats")
@roles("admin","professor")
def stats():
    cid=request.args.get("class_id",type=int); day=request.args.get("date",today().isoformat())
    ok,c=owns_class(cid,current_user())
    if not ok: return fail("Class not found.",403)
    try: dday=date.fromisoformat(str(day)[:10])
    except ValueError: return fail("Invalid date.")
    rows=run("""SELECT COALESCE(a.status,'pending') status,COUNT(*) total
        FROM class_enrollments e LEFT JOIN attendance a ON a.student_id=e.student_id
        AND a.class_id=e.class_id AND a.attendance_date=%s
        WHERE e.class_id=%s AND e.is_active=1 GROUP BY COALESCE(a.status,'pending')""",(dday,cid))[0]
    out={r["status"]:r["total"] for r in rows}
    # Students with no record count as absent only once the class's absent cutoff has passed (or the day is over).
    stamp=now()
    closed=dday<stamp.date() or (dday==stamp.date() and stamp.hour*60+stamp.minute>minutes_of(c["absent_cutoff"]))
    if "pending" in out and closed and runs_on(c,dday): out["absent"]=out.get("absent",0)+out.pop("pending")
    return jsonify(out)
@app.get("/api/device/active-class")
def active_device_class():
    if not device_ok(): return fail("Unauthorized device.",401)
    row=run("SELECT active_class_id FROM devices WHERE is_active=1 ORDER BY id LIMIT 1",one=True)[0]
    return jsonify(class_id=(row or {}).get("active_class_id"))

if __name__=="__main__":
    migrate()
    bootstrap()
    ensure_device()
    app.run(host="0.0.0.0",port=int(os.getenv("PORT","3000")),debug=False)
