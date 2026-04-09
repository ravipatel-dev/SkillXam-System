from flask import Flask, render_template, request, redirect, session, send_file, make_response
from werkzeug.security import generate_password_hash, check_password_hash
from config import get_db_connection

# Playwright PDF
from playwright.sync_api import sync_playwright

import os


app = Flask(__name__)
app.secret_key = "skillxam_secret_key"


# ================= HEALTH =================
@app.route("/health")
def health():
    return "SKILLXAM SERVER WORKING 100%"


# ================= HOME =================
@app.route("/")
def home():
    if "user_id" in session:
        return redirect(
            "/teacher/dashboard" if session["role"] == "teacher"
            else "/student/dashboard"
        )
    return render_template("index.html")


# ================= REGISTER =================
@app.route("/register", methods=["GET", "POST"])
def register():

    message = ""

    if request.method == "POST":

        name = request.form.get("name")
        email = request.form.get("email").strip().lower()
        password = request.form.get("password")
        role = request.form.get("role")

        if not all([name, email, password, role]):
            message = "❌ All fields required"
            return render_template("register.html", message=message)

        hashed_password = generate_password_hash(password)

        db = get_db_connection()
        cur = db.cursor(dictionary=True)

        try:
            # 🔍 Check duplicate email in teachers
            cur.execute("SELECT id FROM teachers WHERE email=%s", (email,))
            teacher_exist = cur.fetchone()

            # 🔍 Check duplicate email in students
            cur.execute("SELECT id FROM students WHERE email=%s", (email,))
            student_exist = cur.fetchone()

            if teacher_exist or student_exist:
                message = "❌ Email already registered"
                return render_template("register.html", message=message)

            # ================= TEACHER =================
            if role == "teacher":

                # Default is_approved = 0 (Pending)
                cur.execute("""
                    INSERT INTO teachers (name, email, password, is_approved)
                    VALUES (%s, %s, %s, 0)
                """, (name, email, hashed_password))

                db.commit()
                db.close()

                return "⏳ Registration Successful! Wait for Admin Approval."

            # ================= STUDENT =================
            else:
                import random
                import string

                # 🔥 Generate Unique Student ID
                while True:
                    student_uid = "SX" + ''.join(random.choices(string.digits, k=6))
                    cur.execute("SELECT id FROM students WHERE student_uid=%s", (student_uid,))
                    if not cur.fetchone():
                        break

                cur.execute("""
                    INSERT INTO students (name, email, password, student_uid)
                    VALUES (%s, %s, %s, %s)
                """, (name, email, hashed_password, student_uid))

                db.commit()
                db.close()

                return redirect("/login")

        except Exception as e:
            db.rollback()
            message = "❌ Something went wrong"

        finally:
            db.close()

    return render_template("register.html", message=message)

# ================= LOGIN =================
@app.route("/login", methods=["GET", "POST"])
def login():
    message = ""

    if request.method == "POST":
        email = request.form.get("email").strip().lower()
        password = request.form.get("password").strip()

        print("\n===== LOGIN ATTEMPT =====")
        print("Entered Email:", email)
        print("Entered Password:", password)

        db = get_db_connection()
        cur = db.cursor(dictionary=True)

        # ================= ADMIN =================
        cur.execute("SELECT * FROM admins WHERE LOWER(email)=%s", (email,))
        admin = cur.fetchone()

        if admin:
            print("Admin Found:", admin["email"])

            if check_password_hash(admin["password"], password):
                print("Admin Password MATCHED ✅")

                session["user_id"] = admin["id"]
                session["name"] = admin["name"]
                session["role"] = "admin"

                db.close()
                return redirect("/admin/dashboard")
            else:
                print("Admin Password NOT MATCHED ❌")
                db.close()
                message = "❌ Invalid Email or Password"
                return render_template("login.html", message=message)

        # ================= TEACHER =================
        cur.execute("SELECT * FROM teachers WHERE LOWER(email)=%s", (email,))
        teacher = cur.fetchone()

        if teacher:
            print("Teacher Found:", teacher["email"])

            if check_password_hash(teacher["password"], password):

                # 🔥 APPROVAL CHECK
                if teacher["is_approved"] == 0:
                    print("Teacher NOT Approved Yet ⏳")
                    db.close()
                    return "⏳ Waiting for Admin Approval"

                print("Teacher Login Success ✅")

                session["user_id"] = teacher["id"]
                session["name"] = teacher["name"]
                session["role"] = "teacher"

                db.close()
                return redirect("/teacher/dashboard")
            else:
                print("Teacher Password Wrong ❌")

        # ================= STUDENT =================
        cur.execute("SELECT * FROM students WHERE LOWER(email)=%s", (email,))
        student = cur.fetchone()

        if student:
            print("Student Found:", student["email"])

            if check_password_hash(student["password"], password):
                print("Student Login Success ✅")

                session["user_id"] = student["id"]
                session["name"] = student["name"]
                session["role"] = "student"

                db.close()
                return redirect("/student/dashboard")
            else:
                print("Student Password Wrong ❌")

        db.close()
        print("No Matching User Found ❌")

        message = "❌ Invalid Email or Password"

    return render_template("login.html", message=message)

# ================= TEACHER DASHBOARD =================
@app.route("/teacher/dashboard")
def teacher_dashboard():
    if session.get("role") != "teacher":
        return redirect("/login")
    return render_template("teacher/dashboard.html", name=session["name"])


# ================= STUDENT DASHBOARD =================
@app.route("/student/dashboard")
def student_dashboard():
    if session.get("role") != "student":
        return redirect("/login")
    return render_template("student/dashboard.html", name=session["name"])

# admin dashboard...........
@app.route("/admin/dashboard")
def admin_dashboard():

    if session.get("role") != "admin":
        return redirect("/login")

    db = get_db_connection()
    cur = db.cursor(dictionary=True)

    cur.execute("SELECT COUNT(*) as total FROM students")
    students = cur.fetchone()["total"]

    cur.execute("SELECT COUNT(*) as total FROM teachers")
    teachers = cur.fetchone()["total"]

    cur.execute("SELECT COUNT(*) as total FROM exams")
    exams = cur.fetchone()["total"]

    db.close()

    return render_template(
        "admin/dashboard.html",
        students=students,
        teachers=teachers,
        exams=exams,
        name=session["name"]
    )
# ================= CREATE EXAM =================
@app.route("/teacher/create-exam", methods=["GET", "POST"])
def create_exam():

    if session.get("role") != "teacher":
        return redirect("/login")

    if request.method == "POST":

        title = request.form.get("title")
        duration = request.form.get("duration")

        if not title or not duration:
            return "Title & Duration required"

        try:
            duration = int(duration)
        except:
            return "Duration must be number"

        db = get_db_connection()
        cur = db.cursor()

        # Always insert as DRAFT
        cur.execute("""
            INSERT INTO exams (title, duration, status)
            VALUES (%s, %s, 'draft')
        """, (title, duration))

        exam_id = cur.lastrowid

        db.commit()
        db.close()

        # After create → go to add question
        return redirect(f"/teacher/add-question?exam_id={exam_id}")

    return render_template("teacher/create_exam.html")

# ================= ADD QUESTION =================
@app.route("/teacher/add-question", methods=["GET", "POST"])
def add_question():
    if session.get("role") != "teacher":
        return redirect("/login")

    exam_id = request.args.get("exam_id")

    if request.method == "POST":
        exam_id = request.form.get("exam_id")
        question = request.form.get("question")
        option_a = request.form.get("option_a")
        option_b = request.form.get("option_b")
        option_c = request.form.get("option_c")
        option_d = request.form.get("option_d")
        correct_option = request.form.get("correct_option")

        db = get_db_connection()
        cur = db.cursor()

        cur.execute("""
            CREATE TABLE IF NOT EXISTS questions (
                id INT AUTO_INCREMENT PRIMARY KEY,
                exam_id INT,
                question TEXT,
                option_a VARCHAR(255),
                option_b VARCHAR(255),
                option_c VARCHAR(255),
                option_d VARCHAR(255),
                correct_option VARCHAR(1)
            )
        """)

        cur.execute("""
            INSERT INTO questions
            (exam_id, question, option_a, option_b, option_c, option_d, correct_option)
            VALUES (%s,%s,%s,%s,%s,%s,%s)
        """, (exam_id, question, option_a, option_b, option_c, option_d, correct_option))

        db.commit()
        db.close()

        return redirect(f"/teacher/add-question?exam_id={exam_id}")

    return render_template("teacher/add_question.html", exam_id=exam_id)


# ================= STUDENT: AVAILABLE EXAMS =================
@app.route("/student/exam")
def student_exam():

    if session.get("role") != "student":
        return redirect("/login")

    db = get_db_connection()
    cur = db.cursor(dictionary=True)

    # Only published + only exams having questions
    cur.execute("""
        SELECT exams.id,
               exams.title,
               exams.duration
        FROM exams
        INNER JOIN questions 
            ON exams.id = questions.exam_id
        WHERE exams.status = 'published'
        GROUP BY exams.id
        ORDER BY exams.id DESC
    """)

    exams = cur.fetchall()
    db.close()

    return render_template("student/exams.html", exams=exams)

# ================= STUDENT: EXAM DETAILS (UPCOMING PAGE) =================
@app.route("/student/exam-details/<int:exam_id>")
def exam_details(exam_id):
    if session.get("role") != "student":
        return redirect("/login")

    db = get_db_connection()
    cur = db.cursor(dictionary=True)

    cur.execute("SELECT * FROM exams WHERE id=%s", (exam_id,))
    exam = cur.fetchone()

    cur.execute("SELECT COUNT(*) as total FROM questions WHERE exam_id=%s", (exam_id,))
    question_count = cur.fetchone()["total"]

    db.close()

    if not exam:
        return "❌ Exam not found"

    if question_count == 0:
        return "❌ No questions added yet"

    return render_template(
        "student/exam_details.html",
        exam=exam,
        question_count=question_count
    )


# ================= STUDENT: START EXAM =================
@app.route("/student/start-exam-details/<int:exam_id>")
def start_exam(exam_id):
    if session.get("role") != "student":
        return redirect("/login")

    db = get_db_connection()
    cur = db.cursor(dictionary=True)

    cur.execute("SELECT * FROM exams WHERE id=%s", (exam_id,))
    exam = cur.fetchone()

    cur.execute("SELECT * FROM questions WHERE exam_id=%s", (exam_id,))
    questions = cur.fetchall()

    db.close()

    if not exam:
        return "❌ Exam not found"
    if not questions:
        return "❌ No questions added yet"

    return render_template(
        "student/start_exam.html",
        questions=questions,
        duration=exam["duration"],
        exam_id=exam_id
    )
# ================= STUDENT: SUBMIT EXAM =================
@app.route("/student/submit-exam/<int:exam_id>", methods=["POST"])
def submit_exam(exam_id):
    if session.get("role") != "student":
        return redirect("/login")

    user_id = session["user_id"]

    db = get_db_connection()
    cur = db.cursor(dictionary=True)

    cur.execute("SELECT * FROM questions WHERE exam_id=%s", (exam_id,))
    questions = cur.fetchall()

    score = 0
    total = len(questions)

    for q in questions:
        ans = request.form.get(f"q{q['id']}")
        if ans == q["correct_option"]:
            score += 1

    cur.execute("""
        CREATE TABLE IF NOT EXISTS results (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT,
            exam_id INT,
            score INT,
            total INT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        INSERT INTO results (user_id, exam_id, score, total)
        VALUES (%s,%s,%s,%s)
    """, (user_id, exam_id, score, total))

    db.commit()
    db.close()

    return redirect("/student/results")

# ================= STUDENT: VIEW RESULTS =================
@app.route("/student/results")
def student_results():

    if session.get("role") != "student":
        return redirect("/login")

    db = get_db_connection()
    cur = db.cursor(dictionary=True)

    cur.execute("""
        SELECT results.id, exams.title,
               results.score, results.total,
               results.created_at
        FROM results
        JOIN exams ON exams.id = results.exam_id
        WHERE results.user_id = %s
        ORDER BY results.created_at DESC
    """, (session["user_id"],))

    results = cur.fetchall()
    db.close()

    return render_template("student/results.html", results=results)

# ================= VIEW CERTIFICATE =================
@app.route("/student/certificate/<int:result_id>")
def certificate_page(result_id):

    if session.get("role") != "student":
        return redirect("/login")

    db = get_db_connection()
    cur = db.cursor(dictionary=True)

    cur.execute("""
        SELECT students.name, exams.title,
               results.score, results.total, results.created_at
        FROM results
        JOIN students ON students.id = results.user_id
        JOIN exams ON exams.id = results.exam_id
        WHERE results.id = %s AND results.user_id = %s
    """, (result_id, session["user_id"]))

    data = cur.fetchone()
    db.close()

    if not data:
        return "Certificate not found"

    return render_template(
        "student/certificate.html",
        name=data["name"],
        exam=data["title"],
        score=data["score"],
        total=data["total"],
        date=data["created_at"],
        result_id=result_id
    )

# ================= DOWNLOAD CERTIFICATE =================
from flask import render_template, make_response, redirect, session
from playwright.sync_api import sync_playwright

@app.route("/download-certificate/<int:result_id>")
def download_certificate(result_id):

    # 🔐 सुरक्षा (student login check)
    if session.get("role") != "student":
        return redirect("/login")

    # 📊 DATABASE DATA FETCH
    db = get_db_connection()
    cur = db.cursor(dictionary=True)

    cur.execute("""
        SELECT students.name, exams.title,
               results.score, results.total, results.created_at
        FROM results
        JOIN students ON students.id = results.user_id
        JOIN exams ON exams.id = results.exam_id
        WHERE results.id = %s
    """, (result_id,))

    data = cur.fetchone()
    db.close()

    if not data:
        return "Certificate not found"

    # 🧾 HTML TEMPLATE RENDER
    html = render_template(
        "student/certificate.html",
        name=data["name"],
        exam=data["title"],
        score=data["score"],
        total=data["total"],
        date=data["created_at"]
    )

    # 🎯 PLAYWRIGHT PDF GENERATION
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        page = browser.new_page(
            viewport={"width": 1200, "height": 750}
        )

        page.set_content(html, wait_until="networkidle")

        pdf = page.pdf(
            width="1100px",
            height="750px",
            print_background=True,
            margin={
                "top": "0px",
                "bottom": "0px",
                "left": "0px",
                "right": "0px"
            }
        )

        browser.close()

    # 📥 RESPONSE DOWNLOAD
    response = make_response(pdf)
    response.headers["Content-Type"] = "application/pdf"
    response.headers["Content-Disposition"] = f"attachment; filename=certificate_{result_id}.pdf"

    return response

# ================= TEACHER: VIEW ALL STUDENT RESULTS =================
@app.route("/teacher/results")
def teacher_results():

    if session.get("role") != "teacher":
        return redirect("/login")

    search = request.args.get("search")

    db = get_db_connection()
    cur = db.cursor(dictionary=True)

    if search:
        cur.execute("""
            SELECT 
                students.student_uid,
                students.name,
                students.email,
                exams.title,
                results.score,
                results.total,
                results.created_at
            FROM results
            JOIN students ON students.id = results.user_id
            JOIN exams ON exams.id = results.exam_id
            WHERE students.name LIKE %s
               OR students.student_uid LIKE %s
               OR students.email LIKE %s
            ORDER BY results.created_at DESC
        """, (f"%{search}%", f"%{search}%", f"%{search}%"))

    else:
        cur.execute("""
            SELECT 
                students.student_uid,
                students.name,
                students.email,
                exams.title,
                results.score,
                results.total,
                results.created_at
            FROM results
            JOIN students ON students.id = results.user_id
            JOIN exams ON exams.id = results.exam_id
            ORDER BY results.created_at DESC
        """)

    results = cur.fetchall()
    cur.close()
    db.close()

    return render_template("teacher/results.html", results=results)


# ================= TEACHER: VIDEO CLASS =================
@app.route("/teacher/video-class")
def video_class():

    if session.get("role") != "teacher":
        return redirect("/login")

    return render_template("teacher/video_class.html")

# ================= MANAGE EXAMS =================
@app.route("/teacher/manage-exams")
def manage_exams():

    if session.get("role") != "teacher":
        return redirect("/login")

    db = get_db_connection()
    cur = db.cursor(dictionary=True)

    cur.execute("SELECT * FROM exams ORDER BY id DESC")
    exams = cur.fetchall()

    db.close()

    return render_template("teacher/manage_exams.html", exams=exams)

# ================= PUBLISH EXAM =================
@app.route("/teacher/publish-exam/<int:exam_id>")
def publish_exam(exam_id):

    if session.get("role") != "teacher":
        return redirect("/login")

    db = get_db_connection()
    cur = db.cursor()

    cur.execute("""
        UPDATE exams
        SET status='published'
        WHERE id=%s
    """, (exam_id,))

    db.commit()
    db.close()

    return redirect("/teacher/manage-exams")

# ================= UNPUBLISH EXAM =================
@app.route("/teacher/unpublish-exam/<int:exam_id>")
def unpublish_exam(exam_id):

    if session.get("role") != "teacher":
        return redirect("/login")

    db = get_db_connection()
    cur = db.cursor()

    cur.execute("""
        UPDATE exams
        SET status='draft'
        WHERE id=%s
    """, (exam_id,))

    db.commit()
    db.close()

    return redirect("/teacher/manage-exams")

# ================= UPLOAD EXAM FILE =================
import os
from flask import request, redirect, session, render_template
from werkzeug.utils import secure_filename

# ===== UPLOAD FOLDER =====
UPLOAD_FOLDER = "static/uploads"
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

# folder auto create (important)
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# ===== ROUTE =====
@app.route("/teacher/upload-exam", methods=["GET", "POST"])
def upload_exam():

    if session.get("role") != "teacher":
        return redirect("/login")

    if request.method == "POST":

        # file check
        file = request.files.get("exam_file")

        if not file or file.filename == "":
            return "❌ No file selected"

        filename = secure_filename(file.filename)
        save_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)

        file.save(save_path)

        return "✅ File Uploaded Successfully"

    return render_template("teacher/upload_exam.html")
# ================= CREATE LIVE MEETING =================
@app.route("/teacher/create-meeting", methods=["GET","POST"])
def create_meeting():

    if request.method == "POST":
        title = request.form["title"]
        meet_link = request.form["meet_link"]
        teacher_id = session["user_id"]

        db = get_db_connection()
        cur = db.cursor()

        cur.execute(
            "INSERT INTO meetings (title, meet_link, teacher_id) VALUES (%s,%s,%s)",
            (title, meet_link, teacher_id)
        )

        db.commit()
        db.close()

        return redirect("/teacher/dashboard")

    return render_template("teacher/create_meeting.html")

# ================= STUDENT LIVE MEETINGS =================
@app.route("/student/live-meetings")
def live_meetings():

    db = get_db_connection()
    cur = db.cursor(dictionary=True)

    cur.execute("""
        SELECT meetings.*, teachers.name 
        FROM meetings 
        JOIN teachers ON teachers.id = meetings.teacher_id
    """)

    meetings = cur.fetchall()
    db.close()

    return render_template("student/meeting.html", meetings=meetings)

# JOIN MEETING PAGE
@app.route("/join-meeting/<int:id>")
def join_meeting(id):

    db = get_db_connection()
    cur = db.cursor(dictionary=True)

    cur.execute("""
        SELECT meetings.*, teachers.name 
        FROM meetings 
        JOIN teachers ON teachers.id = meetings.teacher_id
        WHERE meetings.id=%s
    """, (id,))

    meeting = cur.fetchone()
    db.close()

    return render_template("student/join_live_meeting.html", meeting=meeting)

#============= pending teacher page =========================

@app.route("/admin/pending-teachers")
def pending_teachers():

    if session.get("role") != "admin":
        return redirect("/login")

    db = get_db_connection()
    cur = db.cursor(dictionary=True)

    cur.execute("SELECT * FROM teachers WHERE is_approved=0")
    teachers = cur.fetchall()

    db.close()

    return render_template("admin/pending_teachers.html", teachers=teachers)

# ============admin create ==================

@app.route("/reset-admin")
def reset_admin():

    from werkzeug.security import generate_password_hash

    db = get_db_connection()
    cur = db.cursor()

    hashed = generate_password_hash("admin123")

    cur.execute("""
        UPDATE admins 
        SET password=%s 
        WHERE email=%s
    """, (hashed, "adminskillxam@gmail.com"))

    db.commit()
    db.close()

    return "Password Reset"


# =============password change ======================
@app.route("/force-admin-reset")
def force_admin_reset():

    db = get_db_connection()
    cur = db.cursor()

    new_hash = generate_password_hash("admin123", method="pbkdf2:sha256")

    cur.execute("""
        UPDATE admins 
        SET password=%s 
        WHERE email=%s
    """, (new_hash, "adminskillxam@gmail.com"))

    db.commit()
    db.close()

    return "Admin Password Reset to pbkdf2"


# Approve Teacher Route.....
@app.route("/admin/approve-teacher/<int:teacher_id>")
def approve_teacher(teacher_id):

    if session.get("role") != "admin":
        return redirect("/login")

    db = get_db_connection()
    cur = db.cursor()

    cur.execute("""
        UPDATE teachers
        SET is_approved=1
        WHERE id=%s
    """, (teacher_id,))

    db.commit()
    db.close()

    return redirect("/admin/pending-teachers")


    # ==============REJECT ROUTE=================
    # ================= ADMIN: REJECT TEACHER =================
@app.route("/admin/reject-teacher/<int:teacher_id>")
def reject_teacher(teacher_id):

    if session.get("role") != "admin":
        return redirect("/login")

    db = get_db_connection()
    cur = db.cursor()

    cur.execute("DELETE FROM teachers WHERE id = %s", (teacher_id,))

    db.commit()
    db.close()

    return redirect("/admin/pending-teachers")

#=========== view teacher dashboard ================

@app.route("/admin/view-teacher-dashboard")
def admin_view_teacher_dashboard():

    if session.get("role") != "admin":
        return redirect("/login")

    # Admin teacher dashboard template open karega
    return render_template("teacher/dashboard.html", name="Teacher View (Admin)")

# ================= LOGOUT =================
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")

if __name__ == "__main__":
    app.run(debug=True)
