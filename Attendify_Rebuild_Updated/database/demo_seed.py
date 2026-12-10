"""
Attendify demo data for the Friday demonstration.

Creates (only if missing, so it is safe to run more than once):
  - Department of Computer Studies > BSCS > section 2A
  - 4 instructor accounts
  - The four classes from the Friday timetable, each assigned to an instructor for section 2A
  - 8 demo students (IDs DEMO-0001 ... DEMO-0008) enrolled in all four classes
  - the reader's device record (from DEVICE_API_KEY in backend/.env)

It never deletes anything and never touches existing records.

Run from the project folder:
    py database\\demo_seed.py
Options:
    --days Fri            days the classes meet (default Fri; e.g. --days Mon,Tue,Wed,Thu,Fri to rehearse on any weekday)
    --password SECRET     password for the demo instructor accounts (default: a random one, printed at the end)
    --rfid UID1,UID2,...  optional card UIDs to give to DEMO-0001, DEMO-0002, ... (normally the admin assigns cards in the app)
"""
import argparse, os, secrets, string, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
os.chdir(os.path.join(ROOT, "backend"))          # so backend/.env is found
import app                                       # noqa: E402  (reuses the app's own database helpers)
from werkzeug.security import generate_password_hash   # noqa: E402

PROFESSORS = [
    ("prof.reyes",  "Prof. Ana Reyes"),
    ("prof.santos", "Prof. Mark Santos"),
    ("prof.cruz",   "Prof. Liza Cruz"),
    ("prof.garcia", "Prof. Paolo Garcia"),
]
# code, name, instructor username, start, end, absent cutoff  (the Friday timetable)
CLASSES = [
    ("DSA",       "Data Structures and Algorithms", "prof.reyes",  "07:30", "10:00", "08:30"),
    ("PATHFIT",   "PATHFIT",                        "prof.santos", "10:00", "11:30", "10:45"),
    ("DISCRETE2", "Discrete Mathematics 2",         "prof.cruz",   "13:00", "14:30", "13:45"),
    ("EMBEDDED",  "Embedded Systems",               "prof.garcia", "14:30", "16:00", "15:15"),
]
STUDENTS = [
    "Juan Dela Cruz", "Maria Santos", "Pedro Reyes", "Ana Garcia",
    "Jose Ramos", "Liza Mendoza", "Carlo Bautista", "Grace Aquino",
]


def q(sql, args=(), one=False, commit=False):
    return app.run(sql, args, one, commit)[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", default="Fri")
    ap.add_argument("--password", default="")
    ap.add_argument("--rfid", default="")
    a = ap.parse_args()
    days = app.clean_days(a.days)
    if not days:
        sys.exit("Use day names like Fri or Mon,Tue,Wed.")
    password = a.password or "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(12))
    if len(password) < 10:
        sys.exit("The password must be at least 10 characters.")

    app.migrate(); app.bootstrap(); app.ensure_device()

    # --- department / course / section ---
    dept = q("SELECT id FROM departments WHERE code='DCS'", one=True)
    dept_id = dept["id"] if dept else app.run("INSERT INTO departments(code,name) VALUES('DCS','Department of Computer Studies')", commit=True)[1]
    course = q("SELECT id FROM courses WHERE code='BSCS'", one=True)
    course_id = course["id"] if course else app.run("INSERT INTO courses(department_id,code,name) VALUES(%s,'BSCS','Computer Science')", (dept_id,), commit=True)[1]
    sec = q("SELECT id FROM sections WHERE course_id=%s AND name='2A'", (course_id,), one=True)
    section_id = sec["id"] if sec else app.run("INSERT INTO sections(course_id,name) VALUES(%s,'2A')", (course_id,), commit=True)[1]

    # --- instructors ---
    created_profs = []
    prof_ids = {}
    for username, full_name in PROFESSORS:
        row = q("SELECT id FROM users WHERE username=%s", (username,), one=True)
        if row:
            prof_ids[username] = row["id"]
        else:
            prof_ids[username] = app.run("INSERT INTO users(username,full_name,password_hash,role) VALUES(%s,%s,%s,'professor')",
                                         (username, full_name, generate_password_hash(password)), commit=True)[1]
            created_profs.append(username)

    # --- classes + assignments ---
    made_classes = 0
    for code, name, prof, start, end, cutoff in CLASSES:
        cat = q("SELECT id FROM class_catalog WHERE code=%s", (code,), one=True)
        cat_id = cat["id"] if cat else app.run("INSERT INTO class_catalog(code,name,subject) VALUES(%s,%s,%s)", (code, name, name), commit=True)[1]
        if not q("SELECT id FROM classes WHERE catalog_id=%s AND section_id=%s", (cat_id, section_id), one=True):
            app.run("""INSERT INTO classes(catalog_id,class_code,class_name,subject,section,section_id,schedule_days,professor_id,
                       school_start,school_end,late_grace_minutes,absent_cutoff) VALUES(%s,%s,%s,%s,'2A',%s,%s,%s,%s,%s,10,%s)""",
                    (cat_id, f"{code}-BSCS-2A", name, name, section_id, days, prof_ids[prof], start, end, cutoff), commit=True)
            made_classes += 1

    # --- students + enrollments ---
    uids = [app.uid_clean(x) for x in a.rfid.split(",") if x.strip()]
    made_students = 0
    class_ids = [r["id"] for r in q("SELECT id FROM classes WHERE section_id=%s", (section_id,))]
    for i, full_name in enumerate(STUDENTS, 1):
        sno = f"DEMO-{i:04d}"
        row = q("SELECT id FROM students WHERE student_no=%s", (sno,), one=True)
        if row:
            sid = row["id"]
        else:
            uid = uids[i - 1] if i <= len(uids) else None
            sid = app.run("""INSERT INTO students(student_no,full_name,year_level,course_section,course_id,section_id,rfid_uid)
                             VALUES(%s,%s,'2nd Year','BSCS - 2A',%s,%s,%s)""", (sno, full_name, course_id, section_id, uid), commit=True)[1]
            made_students += 1
        for cid in class_ids:
            app.run("INSERT INTO class_enrollments(class_id,student_id,is_active) VALUES(%s,%s,1) ON DUPLICATE KEY UPDATE is_active=1",
                    (cid, sid), commit=True)

    print("Demo data is ready.")
    print(f"  new instructor accounts: {len(created_profs)}   new classes: {made_classes}   new students: {made_students}")
    print(f"  classes meet on: {days}")
    if created_profs:
        print(f"  instructor usernames: {', '.join(u for u, _ in PROFESSORS)}")
        print(f"  instructor password (new accounts only): {password}")
    print("  Next: sign in as admin > Students > Scan card to assign each demo student's RFID card.")
    print("  Students can register at the sign-in page using their ID (e.g. DEMO-0001) and exact name to link to the record.")


if __name__ == "__main__":
    main()
