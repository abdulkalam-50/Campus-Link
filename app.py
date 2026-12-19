"""CampusLink - academia-industry placement portal (Python + Flask + SQL/SQLite).

Roles
  student    : picks a branch, builds a skill profile, applies to jobs open to that branch
  teacher    : endorses (verifies) skills of students in their branch
  company    : posts jobs for chosen branches, reviews applicants ranked by skill match
  university : approves teachers/companies, allots students to jobs, sees branch-wise placement
"""
import os
import secrets
import sqlite3
from functools import wraps

from flask import (Flask, abort, flash, g, redirect, render_template,
                   request, session, url_for)
from flask_wtf.csrf import CSRFProtect, generate_csrf
from markupsafe import Markup
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "development-only-change-before-deployment")
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")
CSRFProtect(app)
DB = os.environ.get("DATABASE_PATH", os.path.join(os.path.dirname(__file__), "portal.sqlite3"))





BRANCH_SKILLS = {
    "Computer Science & Engineering": ["python", "java", "sql", "flask", "react", "git", "dsa", "c++"],
    "Information Technology": ["java", "sql", "html", "css", "javascript", "react", "networking", "git"],
    "Artificial Intelligence & Data Science": ["python", "machine learning", "pandas", "sql", "tensorflow", "statistics", "excel"],
    "Electronics & Telecommunication": ["embedded c", "arduino", "microcontrollers", "vhdl", "matlab", "pcb design", "iot"],
    "Electrical Engineering": ["plc", "scada", "matlab", "autocad electrical", "power systems", "embedded c"],
    "Mechanical Engineering": ["autocad", "solidworks", "ansys", "catia", "cnc", "thermodynamics", "3d printing"],
    "Civil Engineering": ["autocad", "staad pro", "surveying", "revit", "estimation", "primavera"],
    "Chemical Engineering": ["aspen plus", "process design", "matlab", "quality control", "safety audits"],
    "Instrumentation Engineering": ["plc", "scada", "labview", "control systems", "sensors", "matlab"],
    "Automobile Engineering": ["catia", "solidworks", "ansys", "ev systems", "autocad", "cfd"],
    "Management (MBA)": ["excel", "marketing", "finance", "hr", "power bi", "communication", "sql"],
}
BRANCHES = list(BRANCH_SKILLS)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
  password TEXT NOT NULL, role TEXT NOT NULL, department TEXT DEFAULT '',
  skills TEXT DEFAULT '', about TEXT DEFAULT '', approved INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS endorsements(
  id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL, teacher_id INTEGER NOT NULL,
  skill TEXT NOT NULL, remark TEXT DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY, company_id INTEGER NOT NULL, title TEXT NOT NULL,
  location TEXT NOT NULL, skills TEXT NOT NULL, description TEXT NOT NULL,
  openings INTEGER NOT NULL DEFAULT 1, active INTEGER NOT NULL DEFAULT 1,
  branches TEXT NOT NULL DEFAULT 'All');
CREATE TABLE IF NOT EXISTS applications(
  id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL, job_id INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'Applied', UNIQUE(student_id, job_id));
CREATE TABLE IF NOT EXISTS allotments(
  id INTEGER PRIMARY KEY, student_id INTEGER UNIQUE NOT NULL, job_id INTEGER NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""






def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db


def q(sql, args=(), one=False):
    cur = db().execute(sql, args)
    return cur.fetchone() if one else cur.fetchall()


def setting(key, default="0"):
    row = q("SELECT value FROM settings WHERE key=?", (key,), one=True)
    return row["value"] if row else default


@app.teardown_appcontext
def close_db(error):
    conn = g.pop("db", None)
    if conn:
        conn.close()


def init():
    with app.app_context():
        db().executescript(SCHEMA)



        if "branches" not in [r["name"] for r in q("PRAGMA table_info(jobs)")]:
            db().execute("ALTER TABLE jobs ADD COLUMN branches TEXT NOT NULL DEFAULT 'All'")
        if "kind" not in [r["name"] for r in q("PRAGMA table_info(endorsements)")]:
            db().execute("ALTER TABLE endorsements ADD COLUMN kind TEXT NOT NULL DEFAULT 'endorse'")
        if "active" not in [r["name"] for r in q("PRAGMA table_info(users)")]:
            db().execute("ALTER TABLE users ADD COLUMN active INTEGER NOT NULL DEFAULT 1")
        if not q("SELECT id FROM users LIMIT 1", one=True):
            pw = generate_password_hash(os.environ.get("DEMO_PASSWORD", "demo12345"))
            B = BRANCHES
            db().executemany(
                "INSERT INTO users(name,email,password,role,department,skills,about,approved) VALUES(?,?,?,?,?,?,?,1)",
                [("University Placement Cell", "university@demo.edu", pw, "university", "", "", ""),
                 ("Prof. Meera Kulkarni", "teacher@demo.edu", pw, "teacher", B[0], "", ""),
                 ("Prof. Sanjay Mane", "mech.teacher@demo.edu", pw, "teacher", B[5], "", ""),
                 ("Aarav Patil", "aarav@demo.edu", pw, "student", B[0], "python, flask, sql, git",
                  "Built a small NGO donation portal as a mini project."),
                 ("Sneha Jadhav", "sneha@demo.edu", pw, "student", B[1], "java, sql, react, html",
                  "Interested in full-stack development."),
                 ("Omkar Kadam", "omkar@demo.edu", pw, "student", B[3], "embedded c, arduino, microcontrollers",
                  "Made an Arduino based home automation prototype."),
                 ("Rohan Desai", "rohan@demo.edu", pw, "student", B[5], "autocad, solidworks, ansys",
                  "Designed a gearbox model in SolidWorks."),
                 ("Pooja Shinde", "pooja@demo.edu", pw, "student", B[6], "autocad, staad pro, surveying",
                  "Worked on a small bridge design project."),
                 ("TechNova Solutions", "company@demo.com", pw, "company", "", "",
                  "Software services company hiring fresh graduates."),
                 ("Sahyadri Industries", "sahyadri@demo.com", pw, "company", "", "",
                  "Manufacturing and infrastructure company in Kolhapur.")])
            uid = lambda email: q("SELECT id FROM users WHERE email=?", (email,), one=True)["id"]
            tech, sah = uid("company@demo.com"), uid("sahyadri@demo.com")
            db().executemany(
                "INSERT INTO jobs(company_id,title,location,skills,description,openings,branches) VALUES(?,?,?,?,?,?,?)",
                [(tech, "Python Developer Intern", "Pune", "python, flask, sql, git",
                  "Work on internal web tools with a small backend team.", 2, "|".join(B[:3])),
                 (tech, "Frontend Developer", "Remote", "html, css, javascript, react",
                  "Build responsive interfaces for client dashboards.", 1, "|".join(B[:2])),
                 (tech, "Data Analyst Trainee", "Kolhapur", "python, sql, excel",
                  "Clean data and prepare weekly reports.", 2, "All"),
                 (sah, "Embedded Systems Trainee", "Kolhapur", "embedded c, arduino, microcontrollers",
                  "Develop firmware for industrial controllers.", 2, "|".join([B[3], B[4], B[8]])),
                 (sah, "Design Engineer Trainee", "Kolhapur", "autocad, solidworks, ansys",
                  "Create and test mechanical component designs.", 2, "|".join([B[5], B[9]])),
                 (sah, "Site Engineer Trainee", "Sangli", "autocad, staad pro, surveying",
                  "Assist with site planning and structural checks.", 1, B[6])])
            jid = lambda title: q("SELECT id FROM jobs WHERE title=?", (title,), one=True)["id"]
            db().executemany("INSERT INTO allotments(student_id,job_id) VALUES(?,?)",
                             [(uid("sneha@demo.edu"), jid("Frontend Developer")),
                              (uid("rohan@demo.edu"), jid("Design Engineer Trainee"))])
            db().execute("INSERT INTO endorsements(student_id,teacher_id,skill,remark) VALUES(?,?,?,?)",
                         (uid("aarav@demo.edu"), uid("teacher@demo.edu"), "python", "Strong problem solving in lab work."))
        db().commit()



def skillset(text):
    return {s.strip().lower() for s in (text or "").split(",") if s.strip()}


def match(student_skills, job_skills):
    """Percent of the job's required skills that the student has."""
    need = skillset(job_skills)
    return round(100 * len(skillset(student_skills) & need) / len(need)) if need else 0


def chips(job_skills, student_skills):
    have = skillset(student_skills)
    return [(s, s in have) for s in sorted(skillset(job_skills))]


def job_open_to(job_branches, branch):
    names = set((job_branches or "All").split("|"))
    return "All" in names or not branch or branch in names


app.jinja_env.globals.update(match=match, chips=chips, branches=BRANCHES, job_open_to=job_open_to)



def current_user():
    if "user" not in g:
        g.user = q("SELECT * FROM users WHERE id=?", (session["uid"],), one=True) if "uid" in session else None
    return g.user


@app.context_processor
def inject():
    u, pending = current_user(), 0
    if u and u["role"] == "university":
        pending = q("SELECT COUNT(*) n FROM users WHERE approved=0 AND active=1 AND role!='university'", one=True)["n"]
    return {"user": u, "pending_count": pending,
            "csrf_field": lambda: Markup(f'<input type="hidden" name="csrf_token" value="{generate_csrf()}">')}


def role_required(*roles):
    def deco(f):
        @wraps(f)
        def wrap(*a, **k):
            u = current_user()
            if not u:
                flash("Please sign in first.", "warning")
                return redirect(url_for("login"))
            if roles and u["role"] not in roles:
                abort(403)
            return f(*a, **k)
        return wrap
    return deco


HOME = {"student": "student_home", "teacher": "teacher_home",
        "company": "company_home", "university": "university_home"}


@app.errorhandler(403)
def forbidden(e):
    return render_template("error.html", code=403, text="Your account type cannot open this page."), 403


@app.errorhandler(404)
def not_found(e):
    return render_template("error.html", code=404, text="We could not find that page."), 404



@app.route("/")
def index():
    one = lambda sql: q(sql, one=True)["n"]
    stats = {"students": one("SELECT COUNT(*) n FROM users WHERE role='student'"),
             "companies": one("SELECT COUNT(*) n FROM users WHERE role='company' AND approved=1"),
             "jobs": one("SELECT COUNT(*) n FROM jobs WHERE active=1"),
             "placed": one("SELECT COUNT(*) n FROM allotments")}
    students = {r["department"]: r["n"] for r in q(
        "SELECT department, COUNT(*) n FROM users WHERE role='student' AND active=1 GROUP BY department")}
    open_jobs = q("SELECT j.title, j.branches, c.name company FROM jobs j JOIN users c ON c.id=j.company_id WHERE j.active=1")
    placed = q("""SELECT s.department branch, s.name student, j.title, c.name company FROM allotments a
                  JOIN users s ON s.id=a.student_id JOIN jobs j ON j.id=a.job_id
                  JOIN users c ON c.id=j.company_id ORDER BY a.id DESC""")
    faculty = q("SELECT name, department FROM users WHERE role='teacher' AND approved=1 AND active=1 ORDER BY name")
    cards = []
    for b in BRANCHES:  
        placed_b = [p for p in placed if p["branch"] == b]
        n = students.get(b, 0)
        cards.append({"name": b, "students": n, "skills": BRANCH_SKILLS[b],
                      "jobs": [j for j in open_jobs if job_open_to(j["branches"], b)],
                      "placed": placed_b, "percent": round(100 * len(placed_b) / n) if n else 0,
                      "faculty": [f["name"] for f in faculty if f["department"] == b]})
    return render_template("home.html", stats=stats, cards=cards)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET" and current_user():
        flash(f"You are logged in as {current_user()['name']}. Log out first to register a new account.", "warning")
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        f = request.form
        name, email = f.get("name", "").strip(), f.get("email", "").strip().lower()
        pw, role, dept = f.get("password", ""), f.get("role"), f.get("department", "").strip()
        if role not in ("student", "teacher", "company") or len(name) < 2 or "@" not in email or len(pw) < 8:
            flash("Choose a role, enter a name, a valid email and a password with 8+ characters.", "error")
        elif role in ("student", "teacher") and dept not in BRANCHES:
            flash("Choose your branch.", "error")
        else:
            try:
                cur = db().execute(
                    "INSERT INTO users(name,email,password,role,department,approved) VALUES(?,?,?,?,?,?)",
                    (name, email, generate_password_hash(pw), role, dept if role != "company" else "", 0))
                db().commit()
            except sqlite3.IntegrityError:
                flash("That email is already registered.", "error")
            else:
                if setting("require_approval") == "1":
                    session.clear()  
                    return redirect(url_for("request_sent"))
                session.clear()
                session["uid"] = cur.lastrowid
                flash("Account created. You can use the portal now; the university will review your request.", "success")
                return redirect(url_for("dashboard"))
    return render_template("auth.html", mode="register")


@app.route("/request-sent")
def request_sent():
    return render_template("request_sent.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET" and current_user():
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        u = q("SELECT * FROM users WHERE email=?", (request.form.get("email", "").strip().lower(),), one=True)
        if u and check_password_hash(u["password"], request.form.get("password", "")):
            if not u["active"]:
                flash("This account has been blocked. Please contact the university.", "error")
            elif setting("require_approval") == "1" and not u["approved"] and u["role"] != "university":
                flash("Your request is waiting for university acceptance. Please try again later.", "warning")
            else:
                session.clear()
                session["uid"] = u["id"]
                return redirect(url_for("dashboard"))
        else:
            flash("Invalid email or password.", "error")
    return render_template("auth.html", mode="login")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/dashboard")
@role_required()
def dashboard():
    return redirect(url_for(HOME[current_user()["role"]]))



@app.route("/student", methods=["GET", "POST"])
@role_required("student")
def student_home():
    u = current_user()
    if request.method == "POST":
        dept = request.form.get("department", "").strip()
        if dept not in BRANCHES:
            flash("Choose your branch.", "error")
        else:
            db().execute("UPDATE users SET department=?, skills=?, about=? WHERE id=?",
                         (dept, request.form.get("skills", "").strip(), request.form.get("about", "").strip(), u["id"]))
            db().commit()
            flash("Profile saved.", "success")
        return redirect(url_for("student_home"))
    jobs = q("""SELECT j.*, c.name company, c.approved verified,
                (SELECT status FROM applications a WHERE a.job_id=j.id AND a.student_id=?) status
                FROM jobs j JOIN users c ON c.id=j.company_id WHERE j.active=1""", (u["id"],))
    jobs = sorted((j for j in jobs if job_open_to(j["branches"], u["department"])),
                  key=lambda j: -match(u["skills"], j["skills"]))
    reviews = q("""SELECT e.*, t.name teacher FROM endorsements e
                   JOIN users t ON t.id=e.teacher_id WHERE e.student_id=? ORDER BY e.id DESC""", (u["id"],))
    endorsements = [r for r in reviews if r["kind"] == "endorse"]
    flags = [r for r in reviews if r["kind"] == "flag"]
    allotment = q("""SELECT j.title, j.location, c.name company FROM allotments a
                     JOIN jobs j ON j.id=a.job_id JOIN users c ON c.id=j.company_id
                     WHERE a.student_id=?""", (u["id"],), one=True)
    return render_template("student.html", jobs=jobs, endorsements=endorsements, flags=flags, allotment=allotment,
                           suggestions=BRANCH_SKILLS.get(u["department"], []))


@app.route("/student/skills/remove", methods=["POST"])
@role_required("student")
def remove_skill():
    u, skill = current_user(), request.form.get("skill", "").strip().lower()
    kept = [s for s in (x.strip() for x in (u["skills"] or "").split(",")) if s and s.lower() != skill]
    db().execute("UPDATE users SET skills=? WHERE id=?", (", ".join(kept), u["id"]))
    db().execute("DELETE FROM endorsements WHERE student_id=? AND skill=? AND kind='flag'", (u["id"], skill))
    db().commit()
    flash(f"Removed {skill} from your skills.", "success")
    return redirect(url_for("student_home"))


@app.route("/jobs/<int:job_id>/apply", methods=["POST"])
@role_required("student")
def apply(job_id):
    job = q("SELECT * FROM jobs WHERE id=? AND active=1", (job_id,), one=True)
    if not job:
        abort(404)
    if not job_open_to(job["branches"], current_user()["department"]):
        flash("This job is not open to your branch.", "error")
        return redirect(url_for("student_home"))
    try:
        db().execute("INSERT INTO applications(student_id,job_id) VALUES(?,?)", (current_user()["id"], job_id))
        db().commit()
        flash("Application sent.", "success")
    except sqlite3.IntegrityError:
        flash("You already applied to this job.", "warning")
    return redirect(url_for("student_home"))



@app.route("/teacher")
@role_required("teacher")
def teacher_home():
    students = q("""SELECT s.*, (SELECT COUNT(*) FROM endorsements e WHERE e.student_id=s.id AND e.kind='endorse') endorsed
                    FROM users s WHERE s.role='student' AND s.department=? ORDER BY s.name""",
                 (current_user()["department"],))
    mine = {}
    for r in q("SELECT * FROM endorsements WHERE teacher_id=? ORDER BY id DESC", (current_user()["id"],)):
        mine.setdefault(r["student_id"], []).append(r)
    return render_template("teacher.html", students=students, mine=mine)


@app.route("/teacher/endorse", methods=["POST"])
@role_required("teacher")
def endorse():
    """A teacher either endorses a skill or flags it as inaccurate. Flags are advice only: they never block a student."""
    f = request.form
    sid, skill = f.get("student_id", type=int), f.get("skill", "").strip().lower()
    kind, remark = ("flag" if f.get("kind") == "flag" else "endorse"), f.get("remark", "").strip()
    student = q("SELECT * FROM users WHERE id=? AND role='student' AND department=?",
                (sid, current_user()["department"]), one=True) if sid else None
    if not student or not skill:
        flash("Choose a student from your branch and a skill.", "error")
    elif kind == "flag" and skill not in skillset(student["skills"]):
        flash("That skill is not on the student's profile, so there is nothing to flag.", "error")
    elif kind == "flag" and not remark:
        flash("Add a short remark so the student knows what to correct.", "error")
    else:
        db().execute("INSERT INTO endorsements(student_id,teacher_id,skill,remark,kind) VALUES(?,?,?,?,?)",
                     (sid, current_user()["id"], skill, remark, kind))
        db().commit()
        flash("Skill endorsed." if kind == "endorse" else
              "Flag added. The student can see it and correct their profile. It does not block them.", "success")
    return redirect(url_for("teacher_home"))


@app.route("/teacher/reviews/<int:rid>/withdraw", methods=["POST"])
@role_required("teacher")
def withdraw_review(rid):
    db().execute("DELETE FROM endorsements WHERE id=? AND teacher_id=?", (rid, current_user()["id"]))
    db().commit()
    flash("Review withdrawn.", "success")
    return redirect(url_for("teacher_home"))



@app.route("/company")
@role_required("company")
def company_home():
    u = current_user()
    jobs = []
    for j in q("SELECT * FROM jobs WHERE company_id=? ORDER BY id DESC", (u["id"],)):
        applicants = q("""SELECT a.id aid, a.status, s.name, s.department, s.skills,
                          (SELECT COUNT(*) FROM endorsements e WHERE e.student_id=s.id AND e.kind='endorse') endorsed,
                          (SELECT group_concat(e.skill, ', ') FROM endorsements e WHERE e.student_id=s.id AND e.kind='flag') flagged
                          FROM applications a JOIN users s ON s.id=a.student_id WHERE a.job_id=?""", (j["id"],))
        applicants = sorted(applicants, key=lambda a: -match(a["skills"], j["skills"]))
        jobs.append(dict(j, applicants=applicants))
    hired = q("""SELECT s.name, j.title FROM allotments a JOIN users s ON s.id=a.student_id
                 JOIN jobs j ON j.id=a.job_id WHERE j.company_id=?""", (u["id"],))
    return render_template("company.html", jobs=jobs, hired=hired)


@app.route("/company/jobs", methods=["POST"])
@role_required("company")
def post_job():
    f = request.form
    title, loc, skills, desc = (f.get(k, "").strip() for k in ("title", "location", "skills", "description"))
    openings = f.get("openings", type=int) or 0
    chosen = [b for b in f.getlist("branches") if b in BRANCHES]
    branches = "All" if "All" in f.getlist("branches") or not chosen else "|".join(chosen)
    if not (title and loc and skills and desc) or not 1 <= openings <= 500:
        flash("Fill every field and set openings between 1 and 500.", "error")
    else:
        db().execute("INSERT INTO jobs(company_id,title,location,skills,description,openings,branches) VALUES(?,?,?,?,?,?,?)",
                     (current_user()["id"], title, loc, skills, desc, openings, branches))
        db().commit()
        flash("Job posted.", "success")
    return redirect(url_for("company_home"))


@app.route("/company/applications/<int:aid>", methods=["POST"])
@role_required("company")
def set_status(aid):
    status = request.form.get("status")
    row = q("""SELECT a.id FROM applications a JOIN jobs j ON j.id=a.job_id
               WHERE a.id=? AND j.company_id=?""", (aid, current_user()["id"]), one=True)
    if not row or status not in ("Shortlisted", "Rejected"):
        abort(404)
    db().execute("UPDATE applications SET status=? WHERE id=?", (status, aid))
    db().commit()
    flash(f"Applicant marked {status.lower()}.", "success")
    return redirect(url_for("company_home"))


@app.route("/university")
@role_required("university")
def university_home():
    pending = q("SELECT * FROM users WHERE approved=0 AND active=1 AND role!='university' ORDER BY id")
    students = q("SELECT * FROM users WHERE role='student'")
    allotted = {r["student_id"] for r in q("SELECT student_id FROM allotments")}
    jobs = []
    for j in q("""SELECT j.*, c.name company, (SELECT COUNT(*) FROM allotments a WHERE a.job_id=j.id) filled
                  FROM jobs j JOIN users c ON c.id=j.company_id WHERE j.active=1 ORDER BY j.id"""):
        ranked = sorted(((match(s["skills"], j["skills"]), s) for s in students
                         if s["id"] not in allotted and job_open_to(j["branches"], s["department"])),
                        key=lambda x: -x[0])
        jobs.append(dict(j, candidates=[c for c in ranked if c[0] > 0][:5]))
    placed = q("""SELECT s.name, j.title, c.name company FROM allotments a JOIN users s ON s.id=a.student_id
                  JOIN jobs j ON j.id=a.job_id JOIN users c ON c.id=j.company_id ORDER BY a.id DESC""")
    by_branch = q("""SELECT s.department branch, COUNT(*) total, COUNT(a.id) placed
                     FROM users s LEFT JOIN allotments a ON a.student_id=s.id
                     WHERE s.role='student' AND s.department!='' GROUP BY s.department ORDER BY total DESC""")
    return render_template("university.html", pending=pending, jobs=jobs, placed=placed, by_branch=by_branch,
                           total_students=len(students), unplaced=len(students) - len(allotted))


@app.route("/university/allot", methods=["POST"])
@role_required("university")
def allot():
    jid, sid = request.form.get("job_id", type=int), request.form.get("student_id", type=int)
    job = q("SELECT * FROM jobs WHERE id=?", (jid,), one=True)
    student = q("SELECT * FROM users WHERE id=? AND role='student'", (sid,), one=True)
    if not job or not student:
        abort(404)
    filled = q("SELECT COUNT(*) n FROM allotments WHERE job_id=?", (jid,), one=True)["n"]
    if not job_open_to(job["branches"], student["department"]):
        flash("This job is not open to that student's branch.", "error")
    elif filled >= job["openings"]:
        flash("All openings for this job are filled.", "warning")
    else:
        try:
            db().execute("INSERT INTO allotments(student_id,job_id) VALUES(?,?)", (sid, jid))
            db().execute("UPDATE applications SET status='Shortlisted' WHERE student_id=? AND job_id=? AND status='Applied'", (sid, jid))
            db().commit()
            flash("Student allotted.", "success")
        except sqlite3.IntegrityError:
            flash("That student is already allotted to a job.", "warning")
    return redirect(url_for("university_home"))



@app.route("/account", methods=["GET", "POST"])
@role_required()
def account():
    if request.method == "POST":
        u, new = current_user(), request.form.get("new_password", "")
        if not check_password_hash(u["password"], request.form.get("current_password", "")):
            flash("Current password is incorrect.", "error")
        elif len(new) < 8:
            flash("New password must have 8+ characters.", "error")
        else:
            db().execute("UPDATE users SET password=? WHERE id=?", (generate_password_hash(new), u["id"]))
            db().commit()
            flash("Password changed.", "success")
        return redirect(url_for("account"))
    return render_template("account.html")




@app.route("/admin")
@role_required("university")
def admin():
    role, term = request.args.get("role", ""), request.args.get("q", "").strip()
    sql, args = "SELECT * FROM users WHERE 1=1", []
    if role in ("student", "teacher", "company", "university"):
        sql += " AND role=?"
        args.append(role)
    if term:
        sql += " AND (name LIKE ? OR email LIKE ?)"
        args += [f"%{term}%"] * 2
    users = q(sql + " ORDER BY role, name", args)
    counts = {r["role"]: r["n"] for r in q("SELECT role, COUNT(*) n FROM users GROUP BY role")}
    jobs = q("""SELECT j.*, c.name company,
                (SELECT COUNT(*) FROM allotments a WHERE a.job_id=j.id) filled,
                (SELECT COUNT(*) FROM applications p WHERE p.job_id=j.id) applicants
                FROM jobs j JOIN users c ON c.id=j.company_id ORDER BY j.id DESC""")
    placements = q("""SELECT a.id, s.name student, s.department, j.title, c.name company FROM allotments a
                      JOIN users s ON s.id=a.student_id JOIN jobs j ON j.id=a.job_id
                      JOIN users c ON c.id=j.company_id ORDER BY a.id DESC""")
    requests = q("SELECT * FROM users WHERE approved=0 AND active=1 AND role!='university' ORDER BY id")
    return render_template("admin.html", users=users, counts=counts, jobs=jobs, placements=placements,
                           role=role, term=term, requests=requests,
                           require_approval=setting("require_approval") == "1")


@app.route("/admin/users/<int:uid>/<action>", methods=["POST"])
@role_required("university")
def admin_user(uid, action):
    target = q("SELECT * FROM users WHERE id=?", (uid,), one=True)
    if not target or action not in ("accept", "reject", "verify", "block", "reset", "delete"):
        abort(404)
    if uid == current_user()["id"] and action in ("block", "reject", "delete"):
        flash("You cannot block or delete your own account.", "error")
        return redirect(url_for("admin"))
    if action == "accept":
        db().execute("UPDATE users SET approved=1 WHERE id=?", (uid,))
        msg = f"{target['name']} accepted."
    elif action == "reject":
        db().execute("UPDATE users SET active=0 WHERE id=?", (uid,))
        msg = f"Request from {target['name']} rejected. The account is blocked; unblock or delete it in the users list."
    elif action == "verify":
        db().execute("UPDATE users SET approved=1-approved WHERE id=?", (uid,))
        msg = "Verification updated."
    elif action == "block":
        db().execute("UPDATE users SET active=1-active WHERE id=?", (uid,))
        msg = "Access updated."
    elif action == "reset":
        temp = secrets.token_urlsafe(6)
        db().execute("UPDATE users SET password=? WHERE id=?", (generate_password_hash(temp), uid))
        msg = f"Temporary password for {target['email']}: {temp}  (share it once; they can change it under Account)."
    else:
        for job in q("SELECT id FROM jobs WHERE company_id=?", (uid,)):
            db().execute("DELETE FROM applications WHERE job_id=?", (job["id"],))
            db().execute("DELETE FROM allotments WHERE job_id=?", (job["id"],))
        db().execute("DELETE FROM jobs WHERE company_id=?", (uid,))
        db().execute("DELETE FROM applications WHERE student_id=?", (uid,))
        db().execute("DELETE FROM allotments WHERE student_id=?", (uid,))
        db().execute("DELETE FROM endorsements WHERE student_id=?", (uid,))
        db().execute("DELETE FROM endorsements WHERE teacher_id=?", (uid,))
        db().execute("DELETE FROM users WHERE id=?", (uid,))
        msg = "User deleted."
    db().commit()
    flash(msg, "success")
    return redirect(url_for("admin"))


@app.route("/admin/requests/accept-all", methods=["POST"])
@role_required("university")
def admin_accept_all():
    db().execute("UPDATE users SET approved=1 WHERE approved=0 AND active=1")
    db().commit()
    flash("All pending requests accepted.", "success")
    return redirect(url_for("admin"))


@app.route("/admin/settings", methods=["POST"])
@role_required("university")
def admin_settings():
    value = "1" if request.form.get("require_approval") else "0"
    db().execute("INSERT INTO settings(key,value) VALUES('require_approval',?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (value,))
    db().commit()
    flash("New users must wait for acceptance before logging in." if value == "1"
          else "New users can log in right away and appear under requests.", "success")
    return redirect(url_for("admin"))


@app.route("/admin/jobs/<int:jid>/<action>", methods=["POST"])
@role_required("university")
def admin_job(jid, action):
    if not q("SELECT id FROM jobs WHERE id=?", (jid,), one=True) or action not in ("toggle", "delete"):
        abort(404)
    if action == "toggle":
        db().execute("UPDATE jobs SET active=1-active WHERE id=?", (jid,))
    else:
        db().execute("DELETE FROM applications WHERE job_id=?", (jid,))
        db().execute("DELETE FROM allotments WHERE job_id=?", (jid,))
        db().execute("DELETE FROM jobs WHERE id=?", (jid,))
    db().commit()
    flash("Job updated.", "success")
    return redirect(url_for("admin"))


@app.route("/admin/allotments/<int:aid>/remove", methods=["POST"])
@role_required("university")
def admin_unallot(aid):
    db().execute("DELETE FROM allotments WHERE id=?", (aid,))
    db().commit()
    flash("Placement removed. The student can be allotted again.", "success")
    return redirect(url_for("admin"))


init()
if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
