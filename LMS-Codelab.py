"""
Single-file LMS (Learning Management System) example using Flask.
Features:
- User registration & login (roles: student, teacher)
- Course CRUD (teachers can create/edit/delete their courses)
- Lesson CRUD (teachers create lessons inside courses)
- Enrollment (students can enroll to courses)
- File upload for lesson attachments
- Simple templates embedded vi4a render_template_string (no external files required)
- SQLite database via SQLAlchemy

Run:
1) Create virtualenv: python -m venv venv
2) Activate it and install dependencies:
   pip install flask flask_sqlalchemy flask_wtf flask_login wtforms email_validator
3) Run: python lms_app_full.py
4) Open http://127.0.0.1:5000

Note: This is an example/learning app — not production hardened (no CSRF tokens on file uploads, limited validation).
"""
from flask import Flask, render_template_string, request, redirect, url_for, flash, send_from_directory, abort
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, SubmitField, TextAreaField, SelectField, FileField
from wtforms.validators import DataRequired, Length, EqualTo, Email
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import os
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

app = Flask(__name__)
app.config['SECRET_KEY'] = 'dev-secret-key-change-me'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(BASE_DIR, 'lms.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# -------------------- Models --------------------
class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    role = db.Column(db.String(20), default='student')  # 'student' or 'teacher'
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    courses = db.relationship('Course', backref='owner', lazy=True)
    enrollments = db.relationship('Enrollment', backref='student', lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Course(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)
    owner_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    lessons = db.relationship('Lesson', backref='course', lazy=True, cascade='all, delete')
    enrollments = db.relationship('Enrollment', backref='course', lazy=True, cascade='all, delete')

class Lesson(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    content = db.Column(db.Text, nullable=True)
    attachment = db.Column(db.String(200), nullable=True)  # filename
    course_id = db.Column(db.Integer, db.ForeignKey('course.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Enrollment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    course_id = db.Column(db.Integer, db.ForeignKey('course.id'), nullable=False)
    enrolled_at = db.Column(db.DateTime, default=datetime.utcnow)

# -------------------- Forms --------------------
class RegisterForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired(), Length(min=3, max=80)])
    email = StringField('Email', validators=[DataRequired(), Email()])
    password = PasswordField('Password', validators=[DataRequired(), Length(min=6)])
    confirm = PasswordField('Confirm Password', validators=[DataRequired(), EqualTo('password')])
    role = SelectField('Role', choices=[('student','Student'), ('teacher','Teacher')])
    submit = SubmitField('Register')

class LoginForm(FlaskForm):
    username = StringField('Username or Email', validators=[DataRequired()])
    password = PasswordField('Password', validators=[DataRequired()])
    submit = SubmitField('Login')

class CourseForm(FlaskForm):
    title = StringField('Course Title', validators=[DataRequired(), Length(max=150)])
    description = TextAreaField('Description')
    submit = SubmitField('Save Course')

class LessonForm(FlaskForm):
    title = StringField('Lesson Title', validators=[DataRequired(), Length(max=150)])
    content = TextAreaField('Content')
    attachment = FileField('Attachment (optional)')
    submit = SubmitField('Save Lesson')

# -------------------- Login loader --------------------
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# -------------------- Helpers --------------------
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in {'pdf','png','jpg','jpeg','mp4','docx','pptx'}

# -------------------- Routes --------------------
@app.route('/')
def index():
    courses = Course.query.order_by(Course.created_at.desc()).all()
    return render_template_string(TPL_INDEX, courses=courses)

@app.route('/register', methods=['GET','POST'])
def register():
    form = RegisterForm()
    if form.validate_on_submit():
        if User.query.filter((User.username==form.username.data)|(User.email==form.email.data)).first():
            flash('Username atau email sudah dipakai.', 'warning')
            return redirect(url_for('register'))
        u = User(username=form.username.data, email=form.email.data, role=form.role.data)
        u.set_password(form.password.data)
        db.session.add(u)
        db.session.commit()
        flash('Akun dibuat. Silakan login.', 'success')
        return redirect(url_for('login'))
    return render_template_string(TPL_REGISTER, form=form)

@app.route('/login', methods=['GET','POST'])
def login():
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter((User.username==form.username.data)|(User.email==form.username.data)).first()
        if user and user.check_password(form.password.data):
            login_user(user)
            flash('Berhasil login.', 'success')
            return redirect(url_for('dashboard'))
        flash('Login gagal. Periksa username/email dan password.', 'danger')
    return render_template_string(TPL_LOGIN, form=form)

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Logout berhasil.', 'info')
    return redirect(url_for('index'))

@app.route('/dashboard')
@login_required
def dashboard():
    if current_user.role == 'teacher':
        courses = Course.query.filter_by(owner_id=current_user.id).all()
    else:
        enrollments = Enrollment.query.filter_by(user_id=current_user.id).all()
        courses = [e.course for e in enrollments]
    return render_template_string(TPL_DASHBOARD, courses=courses)

@app.route('/course/create', methods=['GET','POST'])
@login_required
def create_course():
    if current_user.role != 'teacher':
        flash('Hanya teacher yang bisa membuat course.', 'warning')
        return redirect(url_for('index'))
    form = CourseForm()
    if form.validate_on_submit():
        c = Course(title=form.title.data, description=form.description.data, owner_id=current_user.id)
        db.session.add(c)
        db.session.commit()
        flash('Course dibuat.', 'success')
        return redirect(url_for('dashboard'))
    return render_template_string(TPL_COURSE_FORM, form=form, action='Buat Course')

@app.route('/course/<int:course_id>')
def view_course(course_id):
    course = Course.query.get_or_404(course_id)
    enrolled = False
    if current_user.is_authenticated:
        enrolled = Enrollment.query.filter_by(user_id=current_user.id, course_id=course.id).first() is not None
    return render_template_string(TPL_COURSE_VIEW, course=course, enrolled=enrolled)

@app.route('/course/<int:course_id>/edit', methods=['GET','POST'])
@login_required
def edit_course(course_id):
    course = Course.query.get_or_404(course_id)
    if course.owner_id != current_user.id:
        flash('Tidak punya akses edit.', 'danger')
        return redirect(url_for('index'))
    form = CourseForm(obj=course)
    if form.validate_on_submit():
        course.title = form.title.data
        course.description = form.description.data
        db.session.commit()
        flash('Course diperbarui.', 'success')
        return redirect(url_for('view_course', course_id=course.id))
    return render_template_string(TPL_COURSE_FORM, form=form, action='Edit Course')

@app.route('/course/<int:course_id>/delete', methods=['POST'])
@login_required
def delete_course(course_id):
    course = Course.query.get_or_404(course_id)
    if course.owner_id != current_user.id:
        abort(403)
    db.session.delete(course)
    db.session.commit()
    flash('Course dihapus.', 'info')
    return redirect(url_for('dashboard'))

@app.route('/course/<int:course_id>/lesson/create', methods=['GET','POST'])
@login_required
def create_lesson(course_id):
    course = Course.query.get_or_404(course_id)
    if course.owner_id != current_user.id:
        flash('Tidak punya akses membuat lesson di course ini.', 'danger')
        return redirect(url_for('view_course', course_id=course.id))
    form = LessonForm()
    if form.validate_on_submit():
        filename = None
        file = request.files.get('attachment')
        if file and file.filename:
            if allowed_file(file.filename):
                fn = secure_filename(f"{datetime.utcnow().timestamp()}_{file.filename}")
                file.save(os.path.join(app.config['UPLOAD_FOLDER'], fn))
                filename = fn
            else:
                flash('Tipe file tidak didukung.', 'warning')
                return redirect(request.url)
        lesson = Lesson(title=form.title.data, content=form.content.data, attachment=filename, course_id=course.id)
        db.session.add(lesson)
        db.session.commit()
        flash('Lesson dibuat.', 'success')
        return redirect(url_for('view_course', course_id=course.id))
    return render_template_string(TPL_LESSON_FORM, form=form, course=course)

@app.route('/lesson/<int:lesson_id>')
def view_lesson(lesson_id):
    lesson = Lesson.query.get_or_404(lesson_id)
    # access check: if course is private you might check enrollment — here we just show content
    return render_template_string(TPL_LESSON_VIEW, lesson=lesson)

@app.route('/uploads/<path:filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

@app.route('/course/<int:course_id>/enroll', methods=['POST'])
@login_required
def enroll(course_id):
    course = Course.query.get_or_404(course_id)
    if Enrollment.query.filter_by(user_id=current_user.id, course_id=course.id).first():
        flash('Sudah terdaftar.', 'info')
        return redirect(url_for('view_course', course_id=course.id))
    e = Enrollment(user_id=current_user.id, course_id=course.id)
    db.session.add(e)
    db.session.commit()
    flash('Berhasil enroll ke course.', 'success')
    return redirect(url_for('dashboard'))

# -------------------- Simple Templates --------------------
TPL_BASE = """
<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>LMS Mini</title>
  <style>
    body{font-family: Arial, Helvetica, sans-serif; max-width:1000px;margin:20px auto;padding:0 10px}
    header{display:flex;justify-content:space-between;align-items:center}
    nav a{margin-right:10px}
    .card{border:1px solid #ddd;padding:12px;border-radius:8px;margin-bottom:12px}
    form input, form textarea, form select{width:100%;padding:8px;margin:6px 0}
    .small{font-size:0.9em;color:#666}
    .actions{margin-top:8px}
    .btn{display:inline-block;padding:6px 10px;border-radius:6px;text-decoration:none;border:1px solid #ccc}
  </style>
</head>
<body>
<header>
  <h1><a href="{{ url_for('index') }}">LMS Mini</a></h1>
  <nav>
    {% if current_user.is_authenticated %}
      Hi, {{ current_user.username }} ({{ current_user.role }}) |
      <a href="{{ url_for('dashboard') }}">Dashboard</a>
      <a href="{{ url_for('logout') }}">Logout</a>
    {% else %}
      <a href="{{ url_for('login') }}">Login</a>
      <a href="{{ url_for('register') }}">Register</a>
    {% endif %}
  </nav>
</header>
<hr>
{% with messages = get_flashed_messages(with_categories=true) %}
  {% if messages %}
    {% for cat, msg in messages %}
      <div class="card small">{{ msg }}</div>
    {% endfor %}
  {% endif %}
{% endwith %}

{% block content %}{% endblock %}

<footer class="small">Simple LMS example — not for production</footer>
</body>
</html>
"""

TPL_INDEX = """
{% extends none %}
""" + "{{" + "% extends 'base' %}}" + """
"""  # placeholder to avoid Jinja errors when rendering from string
# We'll render index by embedding base then inline content
TPL_INDEX = TPL_BASE.replace('{% block content %}{% endblock %}',
    """
    <h2>Semua Course</h2>
    {% for c in courses %}
      <div class="card">
        <h3><a href="{{ url_for('view_course', course_id=c.id) }}">{{ c.title }}</a></h3>
        <p class="small">Oleh {{ c.owner.username }} — {{ c.created_at.strftime('%Y-%m-%d') }}</p>
        <p>{{ c.description[:250] }}{% if c.description|length > 250 %}...{% endif %}</p>
      </div>
    {% else %}
      <p>Tidak ada course.</p>
    {% endfor %}
    """)

TPL_REGISTER = TPL_BASE.replace('{% block content %}{% endblock %}',
    """
    <h2>Register</h2>
    <form method="POST">
      {{ form.hidden_tag() }}
      {{ form.username.label }}
      {{ form.username }}
      {{ form.email.label }}
      {{ form.email }}
      {{ form.password.label }}
      {{ form.password }}
      {{ form.confirm.label }}
      {{ form.confirm }}
      {{ form.role.label }}
      {{ form.role }}
      <div class="actions">{{ form.submit(class_='btn') }}</div>
    </form>
    """)

TPL_LOGIN = TPL_BASE.replace('{% block content %}{% endblock %}',
    """
    <h2>Login</h2>
    <form method="POST">
      {{ form.hidden_tag() }}
      {{ form.username.label }}
      {{ form.username }}
      {{ form.password.label }}
      {{ form.password }}
      <div class="actions">{{ form.submit(class_='btn') }}</div>
    </form>
    """)

TPL_DASHBOARD = TPL_BASE.replace('{% block content %}{% endblock %}',
    """
    <h2>Dashboard</h2>
    {% if current_user.role == 'teacher' %}
      <a class="btn" href="{{ url_for('create_course') }}">Buat Course Baru</a>
    {% endif %}
    <h3>Your Courses</h3>
    {% for c in courses %}
      <div class="card">
        <h4><a href="{{ url_for('view_course', course_id=c.id) }}">{{ c.title }}</a></h4>
        <p class="small">{{ c.description[:150] }}</p>
      </div>
    {% else %}
      <p>Tidak ada course.</p>
    {% endfor %}
    """)

TPL_COURSE_FORM = TPL_BASE.replace('{% block content %}{% endblock %}',
    """
    <h2>{{ action }}</h2>
    <form method="POST">
      {{ form.hidden_tag() }}
      {{ form.title.label }}
      {{ form.title }}
      {{ form.description.label }}
      {{ form.description }}
      <div class="actions">{{ form.submit(class_='btn') }}</div>
    </form>
    """)

TPL_COURSE_VIEW = TPL_BASE.replace('{% block content %}{% endblock %}',
    """
    <h2>{{ course.title }}</h2>
    <p class="small">Oleh {{ course.owner.username }} — {{ course.created_at.strftime('%Y-%m-%d') }}</p>
    <p>{{ course.description }}</p>
    {% if current_user.is_authenticated %}
      {% if current_user.role == 'teacher' and current_user.id == course.owner_id %}
        <a class="btn" href="{{ url_for('create_lesson', course_id=course.id) }}">Tambah Lesson</a>
        <a class="btn" href="{{ url_for('edit_course', course_id=course.id) }}">Edit Course</a>
        <form method="POST" action="{{ url_for('delete_course', course_id=course.id) }}" style="display:inline">
          <button class="btn" type="submit">Hapus Course</button>
        </form>
      {% elif not enrolled and current_user.role == 'student' %}
        <form method="POST" action="{{ url_for('enroll', course_id=course.id) }}">
          <button class="btn" type="submit">Enroll</button>
        </form>
      {% endif %}
    {% endif %}
    <hr>
    <h3>Lessons</h3>
    {% for l in course.lessons %}
      <div class="card">
        <h4><a href="{{ url_for('view_lesson', lesson_id=l.id) }}">{{ l.title }}</a></h4>
        <p class="small">{{ l.created_at.strftime('%Y-%m-%d') }}</p>
        {% if l.attachment %}
          <p><a href="{{ url_for('uploaded_file', filename=l.attachment) }}">Attachment</a></p>
        {% endif %}
      </div>
    {% else %}
      <p>Tidak ada lesson.</p>
    {% endfor %}
    """)

TPL_LESSON_FORM = TPL_BASE.replace('{% block content %}{% endblock %}',
    """
    <h2>Tambah Lesson untuk {{ course.title }}</h2>
    <form method="POST" enctype="multipart/form-data">
      {{ form.hidden_tag() }}
      {{ form.title.label }}
      {{ form.title }}
      {{ form.content.label }}
      {{ form.content }}
      {{ form.attachment.label }}
      {{ form.attachment }}
      <div class="actions">{{ form.submit(class_='btn') }}</div>
    </form>
    """)

TPL_LESSON_VIEW = TPL_BASE.replace('{% block content %}{% endblock %}',
    """
    <h2>{{ lesson.title }}</h2>
    <p class="small">Course: <a href="{{ url_for('view_course', course_id=lesson.course.id) }}">{{ lesson.course.title }}</a></p>
    <div class="card">
      <p>{{ lesson.content }}</p>
      {% if lesson.attachment %}
        <p><a href="{{ url_for('uploaded_file', filename=lesson.attachment) }}">Unduh Attachment</a></p>
      {% endif %}
    </div>
    """)

# -------------------- Init DB --------------------
with app.app_context():
    db.create_all()

# -------------------- Run --------------------
if __name__ == '__main__':
    app.run(debug=True)
