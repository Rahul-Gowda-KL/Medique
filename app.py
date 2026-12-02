import click
import hashlib
import hmac
import logging
import os
import secrets
import sqlite3
import threading
import time as time_module
from datetime import date, datetime, time, timedelta
from functools import wraps

from flask import Flask, abort, jsonify, redirect, render_template, request, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash


ROOT = os.path.dirname(os.path.abspath(__file__))
DATABASE_PATH = os.environ.get("DATABASE_PATH", os.path.join(ROOT, "hospital.db"))
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
PASSWORD_MIN_LENGTH = 8
SLOT_INTERVAL_MINUTES = 30
REMINDER_LEAD_TIME = timedelta(hours=1)
REMINDER_CHECK_INTERVAL_SECONDS = 60
logger = logging.getLogger(__name__)

app = Flask(__name__, template_folder="templates", static_folder=None)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "1",
)


def get_db_connection():
    conn = sqlite3.connect(DATABASE_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


def _columns(cursor, table):
    cursor.execute('PRAGMA table_info("{}")'.format(table))
    return {row["name"] for row in cursor.fetchall()}


def _add_column(cursor, table, column, definition):
    if column not in _columns(cursor, table):
        cursor.execute('ALTER TABLE "{}" ADD COLUMN "{}" {}'.format(table, column, definition))


def _migrate_legacy_appointments(cursor):
    legacy_columns = (
        ("patient_id", "INTEGER REFERENCES users(id)"),
        ("patient_name", "TEXT"),
        ("patient_age", "INTEGER"),
        ("patient_gender", "TEXT"),
        ("doctor_name", "TEXT"),
        ("appointment_date", "TEXT"),
        ("appointment_time", "TEXT"),
        ("reason", "TEXT"),
        ("status", "TEXT"),
        ("created_at", "TIMESTAMP"),
    )
    for column, definition in legacy_columns:
        _add_column(cursor, "appointments", column, definition)
    cursor.execute("UPDATE appointments SET status = 'pending' WHERE status IS NULL OR trim(status) = ''")
    cursor.execute("UPDATE appointments SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL")


def init_db():
    """Create missing tables and add columns without replacing existing records."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            age INTEGER,
            gender TEXT,
            phone TEXT,
            email TEXT UNIQUE NOT NULL,
            address TEXT,
            password TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS doctors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            specialization TEXT,
            phone TEXT,
            email TEXT,
            available_days TEXT
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS appointments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER,
            patient_name TEXT,
            patient_age INTEGER,
            patient_gender TEXT,
            doctor_name TEXT,
            appointment_date TEXT,
            appointment_time TEXT,
            reason TEXT,
            status TEXT DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (patient_id) REFERENCES users (id)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS admin_accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    _migrate_legacy_appointments(cursor)

    for column, definition in (
        ("start_time", "TEXT"),
        ("end_time", "TEXT"),
        ("is_available", "INTEGER NOT NULL DEFAULT 0"),
        ("is_active", "INTEGER NOT NULL DEFAULT 1"),
    ):
        _add_column(cursor, "doctors", column, definition)

    for column, definition in (
        ("doctor_id", "INTEGER REFERENCES doctors(id)"),
        ("updated_at", "TIMESTAMP"),
        ("reminder_sent_at", "TIMESTAMP"),
    ):
        _add_column(cursor, "appointments", column, definition)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS appointment_preferences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            appointment_id INTEGER NOT NULL REFERENCES appointments(id) ON DELETE CASCADE,
            preference_order INTEGER NOT NULL,
            slot_date TEXT NOT NULL,
            slot_time TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (appointment_id, preference_order),
            UNIQUE (appointment_id, slot_date, slot_time)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS doctor_blockouts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            doctor_id INTEGER NOT NULL REFERENCES doctors(id),
            blocked_date TEXT NOT NULL,
            start_time TEXT,
            end_time TEXT,
            reason TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CHECK ((start_time IS NULL AND end_time IS NULL) OR
                   (start_time IS NOT NULL AND end_time IS NOT NULL AND start_time < end_time))
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS appointment_alternatives (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            appointment_id INTEGER NOT NULL REFERENCES appointments(id) ON DELETE CASCADE,
            proposed_date TEXT NOT NULL,
            proposed_time TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'proposed',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (appointment_id, proposed_date, proposed_time)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS appointment_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            appointment_id INTEGER NOT NULL REFERENCES appointments(id) ON DELETE CASCADE,
            message TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Link existing appointments to existing doctors without changing their identifiers or details.
    cursor.execute("""
        UPDATE appointments
        SET doctor_id = (
            SELECT doctors.id FROM doctors
            WHERE doctors.name = appointments.doctor_name
            ORDER BY doctors.id LIMIT 1
        )
        WHERE doctor_id IS NULL AND doctor_name IS NOT NULL
    """)
    cursor.execute("""
        UPDATE appointments SET status = lower(trim(status))
        WHERE status IS NOT NULL AND status != lower(trim(status))
    """)
    cursor.execute("UPDATE appointments SET status = 'pending' WHERE status IS NULL OR trim(status) = ''")
    cursor.execute("UPDATE appointments SET status = 'cancelled' WHERE status = 'canceled'")
    cursor.execute("UPDATE appointments SET status = 'confirmed' WHERE status = 'approved'")
    cursor.execute("UPDATE appointments SET status = 'rejected' WHERE status = 'denied'")
    cursor.execute("""
        INSERT INTO appointment_preferences (appointment_id, preference_order, slot_date, slot_time)
        SELECT a.id, 1, a.appointment_date, a.appointment_time
        FROM appointments a
        WHERE a.status = 'pending'
          AND a.appointment_date IS NOT NULL AND a.appointment_time IS NOT NULL
          AND NOT EXISTS (
              SELECT 1 FROM appointment_preferences p WHERE p.appointment_id = a.id
          )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_appointments_patient
        ON appointments(patient_id, created_at DESC)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_preferences_appointment
        ON appointment_preferences(appointment_id, preference_order)
    """)
    cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_confirmed_doctor_slot
        ON appointments(doctor_id, appointment_date, appointment_time)
        WHERE status IN ('confirmed', 'completed') AND doctor_id IS NOT NULL
          AND appointment_date IS NOT NULL AND appointment_time IS NOT NULL
    """)
    conn.commit()
    conn.close()


init_db()


def role_required(*roles):
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            role = session.get("role")
            if role not in roles:
                if request.path.startswith("/api/"):
                    if role is not None:
                        return jsonify({"success": False, "message": "Insufficient role"}), 403
                    return jsonify({"success": False, "message": "Authentication required"}), 401
                if role is not None:
                    abort(403)
                login_path = "/admin-login" if "admin" in roles else "/login"
                return redirect(login_path)
            return view(*args, **kwargs)
        return wrapped
    return decorate


def _json_body():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _error(message, status=400):
    return jsonify({"success": False, "message": message}), status


def _is_password_hash(value):
    return isinstance(value, str) and value.startswith(("scrypt:", "pbkdf2:"))


def _verify_patient_password(stored, password):
    if _is_password_hash(stored):
        return check_password_hash(stored, password), False
    legacy_hash = hashlib.sha256(password.encode("utf-8")).hexdigest()
    return hmac.compare_digest(str(stored), legacy_hash), True


def _patient_payload(user):
    return {
        "id": user["id"],
        "name": user["name"],
        "email": user["email"],
        "phone": user["phone"],
        "age": user["age"],
        "gender": user["gender"],
        "address": user["address"],
    }


def _parse_iso_date(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.isoformat() == value else None


def _parse_time(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = time.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if parsed.second or parsed.microsecond or parsed.tzinfo is not None:
        return None
    return parsed


def _doctor_is_available(doctor, on_date):
    if not doctor or not doctor["is_active"] or not doctor["is_available"]:
        return False
    if not doctor["available_days"] or not doctor["start_time"] or not doctor["end_time"]:
        return False
    return WEEKDAYS[on_date.weekday()] in {
        day.strip() for day in doctor["available_days"].split(",") if day.strip()
    }


def _slot_problem(conn, doctor, slot_date, slot_time, ignore_appointment_id=None):
    parsed_date = _parse_iso_date(slot_date)
    parsed_time = _parse_time(slot_time)
    if (
        not parsed_date
        or not parsed_time
        or datetime.combine(parsed_date, parsed_time) <= datetime.now()
    ):
        return "Choose a valid appointment date and time that is not in the past"
    if not _doctor_is_available(doctor, parsed_date):
        return "The doctor is unavailable on the selected date"
    start = _parse_time(doctor["start_time"])
    end = _parse_time(doctor["end_time"])
    candidate_minutes = parsed_time.hour * 60 + parsed_time.minute
    start_minutes = start.hour * 60 + start.minute
    end_minutes = end.hour * 60 + end.minute
    if candidate_minutes < start_minutes or candidate_minutes + SLOT_INTERVAL_MINUTES > end_minutes:
        return "The selected time is outside the doctor's working hours"
    if (candidate_minutes - start_minutes) % SLOT_INTERVAL_MINUTES:
        return "Choose a time that aligns with the doctor's appointment intervals"

    conn.row_factory = sqlite3.Row
    slot_end = (datetime.combine(parsed_date, parsed_time) +
                timedelta(minutes=SLOT_INTERVAL_MINUTES)).time()
    confirmed = conn.execute("""
        SELECT id, appointment_time FROM appointments
        WHERE doctor_id = ? AND appointment_date = ? AND status IN ('confirmed', 'completed')
    """, (doctor["id"], slot_date)).fetchall()
    for appointment in confirmed:
        if appointment["id"] == ignore_appointment_id:
            continue
        occupied_time = _parse_time(appointment["appointment_time"])
        if occupied_time == parsed_time:
            return "That appointment time has already been confirmed"
    blockouts = conn.execute("""
        SELECT start_time, end_time FROM doctor_blockouts
        WHERE doctor_id = ? AND blocked_date = ?
    """, (doctor["id"], slot_date)).fetchall()
    for blockout in blockouts:
        if blockout["start_time"] is None:
            return "The doctor is unavailable during the selected time"
        blocked_start = _parse_time(blockout["start_time"])
        blocked_end = _parse_time(blockout["end_time"])
        if blocked_start and blocked_end and blocked_start < slot_end and blocked_end > parsed_time:
            return "The doctor is unavailable during the selected time"
    return None


def _add_event(conn, appointment_id, message):
    conn.execute(
        "INSERT INTO appointment_events (appointment_id, message) VALUES (?, ?)",
        (appointment_id, message),
    )
    conn.execute(
        "UPDATE appointments SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (appointment_id,),
    )


def _appointment_details(conn, rows):
    appointments = []
    for row in rows:
        appointment = dict(row)
        appointment["preferences"] = [
            dict(item) for item in conn.execute("""
                SELECT id, preference_order, slot_date, slot_time
                FROM appointment_preferences
                WHERE appointment_id = ? ORDER BY preference_order
            """, (appointment["id"],))
        ]
        appointment["alternatives"] = [
            dict(item) for item in conn.execute("""
                SELECT id, proposed_date, proposed_time, status, created_at
                FROM appointment_alternatives
                WHERE appointment_id = ? ORDER BY created_at DESC
            """, (appointment["id"],))
        ]
        appointment["notifications"] = [
            dict(item) for item in conn.execute("""
                SELECT id, message, created_at FROM appointment_events
                WHERE appointment_id = ? ORDER BY id DESC LIMIT 10
            """, (appointment["id"],))
        ]
        appointments.append(appointment)
    return appointments


def send_due_appointment_reminders(now=None):
    """Persist one patient notification when a confirmed appointment is one hour away."""
    now = now or datetime.now()
    now_text = now.isoformat(sep=" ", timespec="seconds")
    cutoff_text = (now + REMINDER_LEAD_TIME).isoformat(sep=" ", timespec="seconds")
    conn = get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        due_appointments = conn.execute("""
            SELECT id, doctor_name, appointment_date, appointment_time
            FROM appointments
            WHERE status = 'confirmed'
              AND reminder_sent_at IS NULL
              AND appointment_date IS NOT NULL
              AND appointment_time IS NOT NULL
              AND appointment_date || ' ' || appointment_time > ?
              AND appointment_date || ' ' || appointment_time <= ?
        """, (now_text, cutoff_text)).fetchall()
        for appointment in due_appointments:
            cursor = conn.execute("""
                UPDATE appointments SET reminder_sent_at = CURRENT_TIMESTAMP
                WHERE id = ? AND reminder_sent_at IS NULL AND status = 'confirmed'
            """, (appointment["id"],))
            if cursor.rowcount:
                _add_event(
                    conn,
                    appointment["id"],
                    "Reminder: your appointment with {} is scheduled for {} at {}.".format(
                        appointment["doctor_name"] or "your doctor",
                        appointment["appointment_date"],
                        appointment["appointment_time"],
                    ),
                )
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
        logger.exception("Could not send due appointment reminders")
        raise
    finally:
        conn.close()


_reminder_scheduler_lock = threading.Lock()
_reminder_scheduler_started = False


def _run_reminder_scheduler():
    while True:
        try:
            send_due_appointment_reminders()
        except sqlite3.Error:
            pass
        time_module.sleep(REMINDER_CHECK_INTERVAL_SECONDS)


def _start_reminder_scheduler():
    global _reminder_scheduler_started
    if app.config.get("TESTING"):
        return
    with _reminder_scheduler_lock:
        if _reminder_scheduler_started:
            return
        worker = threading.Thread(
            target=_run_reminder_scheduler,
            name="appointment-reminder-scheduler",
            daemon=True,
        )
        worker.start()
        _reminder_scheduler_started = True


@app.before_request
def start_reminder_scheduler():
    _start_reminder_scheduler()


@app.route("/api/register", methods=["POST"])
def register():
    data = _json_body()
    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    phone = str(data.get("phone", "")).strip()
    password = data.get("password", "")
    if not all((name, email, phone, password, data.get("confirmPassword"))) or not isinstance(password, str):
        return _error("Name, email, phone, and password are required")
    if password != data.get("confirmPassword"):
        return _error("The new password and confirmation must match")
    if len(password) < PASSWORD_MIN_LENGTH:
        return _error("Password must be at least 8 characters long")
    if len(name) > 120 or len(email) > 254 or len(phone) > 40:
        return _error("One or more fields exceed the allowed length")
    if "@" not in email or email.startswith("@") or email.endswith("@"):
        return _error("Enter a valid email address")
    age = data.get("age")
    if age not in (None, ""):
        try:
            age = int(age)
            if age < 0 or age > 130:
                raise ValueError()
        except (ValueError, TypeError):
            return _error("Enter a valid age")
    gender = str(data.get("gender", "")).strip()
    if gender and gender not in ("Male", "Female", "Other"):
        return _error("Select a valid gender")
    try:
        conn = get_db_connection()
        cursor = conn.execute("""
            INSERT INTO users (name, age, gender, phone, email, address, password)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            name,
            age if age is not None else None,
            gender or None,
            phone,
            email,
            str(data.get("address", "")).strip(),
            generate_password_hash(password),
        ))
        conn.commit()
        conn.close()
        return jsonify({"success": True, "message": "Registration successful"})
    except sqlite3.IntegrityError:
        return _error("An account with that email already exists", 409)


@app.route("/api/login", methods=["POST"])
def patient_login():
    data = _json_body()
    email = str(data.get("email", "")).strip().lower()
    password = data.get("password", "")
    if not email or not isinstance(password, str) or not password:
        return _error("Please enter email and password")
    conn = get_db_connection()
    user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if not user:
        conn.close()
        return _error("Invalid email or password", 401)
    valid, legacy = _verify_patient_password(user["password"], password)
    if not valid:
        conn.close()
        return _error("Invalid email or password", 401)
    if legacy:
        conn.execute(
            "UPDATE users SET password = ? WHERE id = ?",
            (generate_password_hash(password), user["id"]),
        )
        conn.commit()
        user = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
    conn.close()
    session.clear()
    session.update(role="patient", user_id=user["id"])
    return jsonify({"success": True, "message": "Login successful", "user": _patient_payload(user)})


@app.route("/api/admin/login", methods=["POST"])
def admin_login():
    data = _json_body()
    username = str(data.get("username", "")).strip()
    password = data.get("password", "")
    if not username or not isinstance(password, str) or not password:
        return _error("Please enter username and password")
    conn = get_db_connection()
    admin = conn.execute(
        "SELECT id, username, password_hash FROM admin_accounts WHERE username = ?",
        (username,),
    ).fetchone()
    conn.close()
    if not admin or not check_password_hash(admin["password_hash"], password):
        return _error("Invalid username or password", 401)
    session.clear()
    session.update(role="admin", admin_id=admin["id"], admin_username=admin["username"])
    return jsonify({
        "success": True,
        "message": "Login successful",
        "user": {"id": admin["id"], "username": admin["username"], "role": "admin"},
    })


@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    response = jsonify({"success": True, "message": "Logged out successfully"})
    response.delete_cookie(app.config.get("SESSION_COOKIE_NAME", "session"))
    return response


@app.route("/api/me")
@role_required("patient", "admin")
def current_session():
    if session["role"] == "admin":
        return jsonify({"success": True, "user": {
            "role": "admin", "username": session["admin_username"], "id": session["admin_id"]
        }})
    conn = get_db_connection()
    user = conn.execute("SELECT * FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    conn.close()
    if not user:
        session.clear()
        return _error("Session user no longer exists", 401)
    return jsonify({"success": True, "user": dict(_patient_payload(user), role="patient")})


@app.route("/api/profile", methods=["GET", "PUT"])
@role_required("patient")
def patient_profile():
    conn = get_db_connection()
    if request.method == "GET":
        user = conn.execute("SELECT * FROM users WHERE id = ?", (session["user_id"],)).fetchone()
        conn.close()
        if not user:
            return _error("Patient account not found", 404)
        return jsonify({"success": True, "profile": _patient_payload(user)})

    data = _json_body()
    name = str(data.get("name", "")).strip()
    phone = str(data.get("phone", "")).strip()
    if not name or not phone:
        conn.close()
        return _error("Name and phone are required")
    age = data.get("age")
    if age not in (None, ""):
        try:
            age = int(age)
            if age < 0 or age > 130:
                raise ValueError()
        except (ValueError, TypeError):
            conn.close()
            return _error("Enter a valid age")
    conn.execute("""
        UPDATE users SET name = ?, age = ?, gender = ?, phone = ?, address = ?
        WHERE id = ?
    """, (
        name, age if age is not None else None, str(data.get("gender", "")).strip() or None,
        phone, str(data.get("address", "")).strip(), session["user_id"],
    ))
    conn.commit()
    user = conn.execute("SELECT * FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    conn.close()
    return jsonify({"success": True, "message": "Profile updated", "profile": _patient_payload(user)})


@app.route("/api/doctors", methods=["GET", "POST"])
@role_required("patient", "admin")
def doctors():
    conn = get_db_connection()
    if request.method == "GET":
        where = "" if session["role"] == "admin" else "WHERE is_active = 1"
        rows = conn.execute("""
            SELECT id, name, specialization, phone, email, available_days,
                   start_time, end_time, is_available, is_active
            FROM doctors """ + where + " ORDER BY name").fetchall()
        conn.close()
        return jsonify({"success": True, "doctors": [dict(row) for row in rows]})
    if session["role"] != "admin":
        conn.close()
        return _error("Administrator access required", 403)
    data = _json_body()
    name = str(data.get("name", "")).strip()
    specialization = str(data.get("specialization", "")).strip()
    if not name or not specialization:
        conn.close()
        return _error("Doctor name and specialization are required")
    days = _normalize_days(data.get("available_days", []))
    start_time, end_time = data.get("start_time"), data.get("end_time")
    has_schedule = bool(start_time or end_time)
    if has_schedule and not _valid_schedule(days, start_time, end_time):
        conn.close()
        return _error("Provide valid working days and a start/end time range")
    is_available = int(bool(data.get("is_available", False)))
    if is_available and not _valid_schedule(days, start_time, end_time):
        conn.close()
        return _error("A doctor cannot be marked available without a working schedule")
    if has_schedule:
        start_time = _parse_time(start_time).strftime("%H:%M")
        end_time = _parse_time(end_time).strftime("%H:%M")
    cursor = conn.execute("""
        INSERT INTO doctors
        (name, specialization, phone, email, available_days, start_time, end_time, is_available)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        name, specialization, str(data.get("phone", "")).strip(),
        str(data.get("email", "")).strip(), ",".join(days),
        start_time or None, end_time or None, is_available,
    ))
    conn.commit()
    doctor_id = cursor.lastrowid
    conn.close()
    return jsonify({"success": True, "message": "Doctor added", "doctor_id": doctor_id}), 201


def _normalize_days(value):
    if isinstance(value, str):
        values = value.split(",")
    elif isinstance(value, list):
        values = value
    else:
        return []
    selected = {str(day).strip()[:3].title() for day in values if str(day).strip()}
    return [day for day in WEEKDAYS if day in selected]


def _valid_schedule(days, start_time, end_time):
    start = _parse_time(start_time)
    end = _parse_time(end_time)
    return bool(days and start and end and start < end)


@app.route("/api/doctors/<int:doctor_id>", methods=["PUT", "DELETE"])
@role_required("admin")
def edit_doctor(doctor_id):
    conn = get_db_connection()
    existing = conn.execute("SELECT * FROM doctors WHERE id = ?", (doctor_id,)).fetchone()
    if not existing:
        conn.close()
        return _error("Doctor not found", 404)
    if request.method == "DELETE":
        conn.execute("UPDATE doctors SET is_active = 0, is_available = 0 WHERE id = ?", (doctor_id,))
        conn.commit()
        conn.close()
        return jsonify({"success": True, "message": "Doctor deactivated; appointment history was preserved"})

    data = _json_body()
    name = str(data.get("name", existing["name"])).strip()
    specialization = str(data.get("specialization", existing["specialization"] or "")).strip()
    days = _normalize_days(data.get("available_days", existing["available_days"] or ""))
    start_time = data.get("start_time", existing["start_time"])
    end_time = data.get("end_time", existing["end_time"])
    if not name or not specialization or not _valid_schedule(days, start_time, end_time):
        conn.close()
        return _error("Doctor name, specialization, working days, and valid working hours are required")
    start_time = _parse_time(start_time).strftime("%H:%M")
    end_time = _parse_time(end_time).strftime("%H:%M")
    is_available = int(bool(data.get("is_available", existing["is_available"])))
    if is_available and not days:
        conn.close()
        return _error("A doctor cannot be marked available without a working schedule")
    conn.execute("""
        UPDATE doctors SET name = ?, specialization = ?, phone = ?, email = ?,
            available_days = ?, start_time = ?, end_time = ?, is_available = ?,
            is_active = ?
        WHERE id = ?
    """, (
        name, specialization,
        str(data.get("phone", existing["phone"] or "")).strip(),
        str(data.get("email", existing["email"] or "")).strip(),
        ",".join(days), start_time, end_time, is_available,
        int(bool(data.get("is_active", existing["is_active"]))), doctor_id,
    ))
    conn.commit()
    conn.close()
    return jsonify({"success": True, "message": "Doctor details updated"})


@app.route("/api/doctors/<int:doctor_id>/availability")
@role_required("patient", "admin")
def doctor_availability(doctor_id):
    slot_date = request.args.get("date", "")
    parsed_date = _parse_iso_date(slot_date)
    if not parsed_date or parsed_date < date.today():
        return _error("Provide a valid date that is not in the past")
    conn = get_db_connection()
    doctor = conn.execute("SELECT * FROM doctors WHERE id = ?", (doctor_id,)).fetchone()
    if not doctor or not doctor["is_active"]:
        conn.close()
        return _error("Doctor not found or unavailable", 404)
    slots = []
    if _doctor_is_available(doctor, parsed_date):
        start = _parse_time(doctor["start_time"])
        end = _parse_time(doctor["end_time"])
        if start and end:
            current = datetime.combine(parsed_date, start)
            finish = datetime.combine(parsed_date, end)
            while current + timedelta(minutes=SLOT_INTERVAL_MINUTES) <= finish:
                candidate = current.strftime("%H:%M")
                if not _slot_problem(conn, doctor, slot_date, candidate):
                    slots.append(candidate)
                current += timedelta(minutes=SLOT_INTERVAL_MINUTES)
    conn.close()
    return jsonify({"success": True, "date": slot_date, "slots": slots})


@app.route("/api/doctors/<int:doctor_id>/blockouts", methods=["GET", "POST"])
@role_required("admin")
def doctor_blockouts(doctor_id):
    conn = get_db_connection()
    doctor = conn.execute("SELECT id FROM doctors WHERE id = ?", (doctor_id,)).fetchone()
    if not doctor:
        conn.close()
        return _error("Doctor not found", 404)
    if request.method == "GET":
        rows = conn.execute("""
            SELECT id, blocked_date, start_time, end_time, reason
            FROM doctor_blockouts WHERE doctor_id = ? ORDER BY blocked_date, start_time
        """, (doctor_id,)).fetchall()
        conn.close()
        return jsonify({"success": True, "blockouts": [dict(row) for row in rows]})
    data = _json_body()
    blocked_date = data.get("date")
    start_time, end_time = data.get("start_time"), data.get("end_time")
    if not _parse_iso_date(blocked_date):
        conn.close()
        return _error("Provide a valid blockout date")
    if (start_time or end_time) and (
        not _parse_time(start_time) or not _parse_time(end_time) or start_time >= end_time
    ):
        conn.close()
        return _error("Provide a valid start and end time, or leave both empty for the full day")
    if start_time:
        start_time = _parse_time(start_time).strftime("%H:%M")
        end_time = _parse_time(end_time).strftime("%H:%M")
    conn.execute("""
        INSERT INTO doctor_blockouts (doctor_id, blocked_date, start_time, end_time, reason)
        VALUES (?, ?, ?, ?, ?)
    """, (doctor_id, blocked_date, start_time or None, end_time or None, data.get("reason", "")))
    conn.commit()
    conn.close()
    return jsonify({"success": True, "message": "Availability block added"}), 201


@app.route("/api/doctor-blockouts/<int:blockout_id>", methods=["DELETE"])
@role_required("admin")
def delete_doctor_blockout(blockout_id):
    conn = get_db_connection()
    cursor = conn.execute("DELETE FROM doctor_blockouts WHERE id = ?", (blockout_id,))
    conn.commit()
    conn.close()
    if not cursor.rowcount:
        return _error("Availability block not found", 404)
    return jsonify({"success": True, "message": "Availability block removed"})


@app.route("/api/appointments", methods=["POST"])
@role_required("patient")
def request_appointment():
    data = _json_body()
    doctor_id = data.get("doctor_id")
    preferences = data.get("slots")
    if not isinstance(doctor_id, int) or not isinstance(preferences, list) or len(preferences) not in (2, 3):
        return _error("Select a doctor and submit two or three preferred slots")
    normalized_slots = []
    for slot in preferences:
        if not isinstance(slot, dict):
            return _error("Each preferred slot must include a date and time")
        slot_date, slot_time = slot.get("date"), slot.get("time")
        parsed_date = _parse_iso_date(slot_date)
        parsed_time = _parse_time(slot_time)
        if not parsed_date or not parsed_time:
            return _error("Each preferred slot must use a valid date and time")
        slot_date = parsed_date.isoformat()
        slot_time = parsed_time.strftime("%H:%M")
        if (slot_date, slot_time) in normalized_slots:
            return _error("Preferred slots must be different")
        normalized_slots.append((slot_date, slot_time))

    conn = get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        doctor = conn.execute("SELECT * FROM doctors WHERE id = ?", (doctor_id,)).fetchone()
        user = conn.execute("SELECT * FROM users WHERE id = ?", (session["user_id"],)).fetchone()
        if not user:
            conn.rollback()
            return _error("Patient account not found", 404)
        if not doctor or not doctor["is_active"] or not doctor["is_available"]:
            conn.rollback()
            return _error("The selected doctor is currently unavailable", 409)
        for slot_date, slot_time in normalized_slots:
            problem = _slot_problem(conn, doctor, slot_date, slot_time)
            if problem:
                conn.rollback()
                return _error(problem, 409)
        cursor = conn.execute("""
            INSERT INTO appointments
            (patient_id, patient_name, patient_age, patient_gender, doctor_id, doctor_name,
             appointment_date, appointment_time, reason, status)
            VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, ?, 'pending')
        """, (
            user["id"], user["name"], user["age"], user["gender"], doctor["id"],
            doctor["name"], str(data.get("reason", "")).strip(),
        ))
        appointment_id = cursor.lastrowid
        for order, (slot_date, slot_time) in enumerate(normalized_slots, start=1):
            conn.execute("""
                INSERT INTO appointment_preferences
                (appointment_id, preference_order, slot_date, slot_time)
                VALUES (?, ?, ?, ?)
            """, (appointment_id, order, slot_date, slot_time))
        _add_event(conn, appointment_id, "Appointment request submitted and is pending administrator approval")
        conn.commit()
        return jsonify({"success": True, "message": "Appointment request submitted", "appointment_id": appointment_id}), 201
    except sqlite3.IntegrityError:
        conn.rollback()
        return _error("A selected slot or request conflicts with current database records", 409)
    finally:
        conn.close()


@app.route("/api/appointments/mine")
@role_required("patient")
def patient_appointments():
    conn = get_db_connection()
    rows = conn.execute("""
        SELECT a.*, d.specialization AS doctor_specialization
        FROM appointments a LEFT JOIN doctors d ON d.id = a.doctor_id
        WHERE a.patient_id = ?
        ORDER BY a.created_at DESC, a.id DESC
    """, (session["user_id"],)).fetchall()
    appointments = _appointment_details(conn, rows)
    conn.close()
    return jsonify({"success": True, "appointments": appointments})


@app.route("/api/appointments/all")
@role_required("admin")
def all_appointments():
    conn = get_db_connection()
    rows = conn.execute("""
        SELECT a.*, d.specialization AS doctor_specialization,
               u.email AS patient_email, u.phone AS patient_phone,
               u.address AS patient_address
        FROM appointments a
        LEFT JOIN doctors d ON d.id = a.doctor_id
        LEFT JOIN users u ON u.id = a.patient_id
        ORDER BY CASE a.status WHEN 'pending' THEN 0 ELSE 1 END, a.created_at DESC, a.id DESC
    """).fetchall()
    appointments = _appointment_details(conn, rows)
    conn.close()
    return jsonify({"success": True, "appointments": appointments})


@app.route("/api/appointments/<int:appointment_id>/approve", methods=["POST"])
@role_required("admin")
def approve_appointment(appointment_id):
    data = _json_body()
    preference_id = data.get("preference_id")
    if not isinstance(preference_id, int):
        return _error("Select one of the patient's preferred slots")
    conn = get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        appointment = conn.execute(
            "SELECT * FROM appointments WHERE id = ?", (appointment_id,)
        ).fetchone()
        preference = conn.execute("""
            SELECT * FROM appointment_preferences
            WHERE id = ? AND appointment_id = ?
        """, (preference_id, appointment_id)).fetchone()
        if not appointment or appointment["status"] != "pending":
            conn.rollback()
            return _error("Only pending requests can be approved", 409)
        if not preference:
            conn.rollback()
            return _error("The selected slot is not one of this patient's preferences", 400)
        doctor = conn.execute(
            "SELECT * FROM doctors WHERE id = ?", (appointment["doctor_id"],)
        ).fetchone()
        selected_date = _parse_iso_date(preference["slot_date"]).isoformat()
        selected_time = _parse_time(preference["slot_time"]).strftime("%H:%M")
        problem = _slot_problem(
            conn, doctor, selected_date, selected_time, appointment_id
        )
        if problem:
            conn.rollback()
            return _error(problem, 409)
        conn.execute("""
            UPDATE appointments
            SET status = 'confirmed', appointment_date = ?, appointment_time = ?
            WHERE id = ? AND status = 'pending'
        """, (selected_date, selected_time, appointment_id))
        _add_event(
            conn, appointment_id,
            "Appointment confirmed for {} at {}".format(selected_date, selected_time),
        )
        conn.commit()
        return jsonify({"success": True, "message": "Appointment approved"})
    except sqlite3.IntegrityError:
        conn.rollback()
        return _error("That doctor and time slot has already been confirmed", 409)
    finally:
        conn.close()


@app.route("/api/appointments/<int:appointment_id>/reject", methods=["POST"])
@role_required("admin")
def reject_appointment(appointment_id):
    data = _json_body()
    reason = str(data.get("reason", "")).strip()
    conn = get_db_connection()
    cursor = conn.execute("""
        UPDATE appointments SET status = 'rejected'
        WHERE id = ? AND status = 'pending'
    """, (appointment_id,))
    if cursor.rowcount:
        _add_event(conn, appointment_id, "Appointment request rejected" + (": " + reason if reason else ""))
    conn.commit()
    conn.close()
    if not cursor.rowcount:
        return _error("Only pending requests can be rejected", 409)
    return jsonify({"success": True, "message": "Appointment request rejected"})


@app.route("/api/appointments/<int:appointment_id>/alternatives", methods=["POST"])
@role_required("admin")
def suggest_alternative(appointment_id):
    data = _json_body()
    proposed_date, proposed_time = data.get("date"), data.get("time")
    parsed_date, parsed_time = _parse_iso_date(proposed_date), _parse_time(proposed_time)
    if not parsed_date or not parsed_time:
        return _error("Provide a valid alternative date and time")
    proposed_date = parsed_date.isoformat()
    proposed_time = parsed_time.strftime("%H:%M")
    conn = get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        appointment = conn.execute(
            "SELECT * FROM appointments WHERE id = ?", (appointment_id,)
        ).fetchone()
        if not appointment or appointment["status"] != "pending":
            conn.rollback()
            return _error("Only pending requests can receive alternatives", 409)
        doctor = conn.execute("SELECT * FROM doctors WHERE id = ?", (appointment["doctor_id"],)).fetchone()
        problem = _slot_problem(conn, doctor, proposed_date, proposed_time)
        if problem:
            conn.rollback()
            return _error(problem, 409)
        conn.execute("""
            INSERT INTO appointment_alternatives (appointment_id, proposed_date, proposed_time)
            VALUES (?, ?, ?)
        """, (appointment_id, proposed_date, proposed_time))
        _add_event(
            conn, appointment_id,
            "Administrator suggested an alternative: {} at {}".format(proposed_date, proposed_time),
        )
        conn.commit()
        return jsonify({"success": True, "message": "Alternative sent to patient"}), 201
    except sqlite3.IntegrityError:
        conn.rollback()
        return _error("That alternative has already been suggested", 409)
    finally:
        conn.close()


@app.route("/api/appointments/<int:appointment_id>/alternatives/<int:alternative_id>/request", methods=["POST"])
@role_required("patient")
def request_alternative(appointment_id, alternative_id):
    conn = get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        appointment = conn.execute("""
            SELECT * FROM appointments WHERE id = ? AND patient_id = ?
        """, (appointment_id, session["user_id"])).fetchone()
        alternative = conn.execute("""
            SELECT * FROM appointment_alternatives
            WHERE id = ? AND appointment_id = ? AND status = 'proposed'
        """, (alternative_id, appointment_id)).fetchone()
        if not appointment or appointment["status"] != "pending" or not alternative:
            conn.rollback()
            return _error("This alternative is no longer available", 409)
        count = conn.execute(
            "SELECT COUNT(*) FROM appointment_preferences WHERE appointment_id = ?",
            (appointment_id,),
        ).fetchone()[0]
        if count >= 3:
            conn.rollback()
            return _error("This request already has three preferred slots", 409)
        doctor = conn.execute("SELECT * FROM doctors WHERE id = ?", (appointment["doctor_id"],)).fetchone()
        problem = _slot_problem(conn, doctor, alternative["proposed_date"], alternative["proposed_time"])
        if problem:
            conn.rollback()
            return _error(problem, 409)
        conn.execute("""
            INSERT INTO appointment_preferences
            (appointment_id, preference_order, slot_date, slot_time)
            VALUES (?, ?, ?, ?)
        """, (
            appointment_id, count + 1, alternative["proposed_date"], alternative["proposed_time"],
        ))
        conn.execute("UPDATE appointment_alternatives SET status = 'requested' WHERE id = ?", (alternative_id,))
        _add_event(conn, appointment_id, "Alternative added as a preferred slot; awaiting administrator approval")
        conn.commit()
        return jsonify({"success": True, "message": "Alternative requested; it still needs administrator approval"})
    except sqlite3.IntegrityError:
        conn.rollback()
        return _error("That slot is already among this request's preferences", 409)
    finally:
        conn.close()


@app.route("/api/appointments/<int:appointment_id>/cancel", methods=["POST"])
@role_required("patient")
def patient_cancel_appointment(appointment_id):
    conn = get_db_connection()
    cursor = conn.execute("""
        UPDATE appointments SET status = 'cancelled'
        WHERE id = ? AND patient_id = ? AND status IN ('pending', 'confirmed')
    """, (appointment_id, session["user_id"]))
    if cursor.rowcount:
        _add_event(conn, appointment_id, "Appointment cancelled by patient")
    conn.commit()
    conn.close()
    if not cursor.rowcount:
        return _error("This appointment cannot be cancelled", 409)
    return jsonify({"success": True, "message": "Appointment cancelled"})


@app.route("/api/appointments/<int:appointment_id>/status", methods=["PUT"])
@role_required("admin")
def update_appointment_status(appointment_id):
    status = _json_body().get("status")
    if status not in ("cancelled", "completed"):
        return _error("Administrators may mark confirmed appointments cancelled or completed")
    conn = get_db_connection()
    cursor = conn.execute("""
        UPDATE appointments SET status = ?
        WHERE id = ? AND status = 'confirmed'
    """, (status, appointment_id))
    if cursor.rowcount:
        _add_event(conn, appointment_id, "Appointment marked {}".format(status))
    conn.commit()
    conn.close()
    if not cursor.rowcount:
        return _error("Only confirmed appointments can be changed to this status", 409)
    return jsonify({"success": True, "message": "Appointment status updated"})


@app.route("/api/patients")
@role_required("admin")
def all_patients():
    conn = get_db_connection()
    rows = conn.execute("""
        SELECT id, name, age, gender, phone, email, address, created_at
        FROM users ORDER BY name
    """).fetchall()
    conn.close()
    return jsonify({"success": True, "patients": [dict(row) for row in rows]})


@app.route("/api/patients/<int:patient_id>/appointments")
@role_required("admin")
def patient_appointment_history(patient_id):
    conn = get_db_connection()
    rows = conn.execute("""
        SELECT a.*, d.specialization AS doctor_specialization
        FROM appointments a LEFT JOIN doctors d ON d.id = a.doctor_id
        WHERE a.patient_id = ? ORDER BY a.created_at DESC, a.id DESC
    """, (patient_id,)).fetchall()
    appointments = _appointment_details(conn, rows)
    conn.close()
    return jsonify({"success": True, "appointments": appointments})


@app.route("/")
@app.route("/index")
@app.route("/index.html")
def home():
    return render_template("index.html")


@app.route("/login")
@app.route("/login.html")
def login_page():
    if session.get("role") == "patient":
        return redirect("/patient")
    if session.get("role") == "admin":
        return redirect("/admin")
    return render_template("login.html")


@app.route("/admin-login")
def admin_login_page():
    if session.get("role") == "admin":
        return redirect("/admin")
    if session.get("role") == "patient":
        abort(403)
    return render_template("admin-login.html")


@app.route("/register")
@app.route("/register.html")
def register_page():
    return render_template("register.html")


@app.route("/patient")
@app.route("/patient.html")
@role_required("patient")
def patient_page():
    return render_template("patient.html")


@app.route("/appointment")
@app.route("/appointment.html")
@role_required("patient")
def appointment_page():
    return redirect("/patient")


@app.route("/admin")
@app.route("/admin.html")
@role_required("admin")
def admin_page():
    return render_template("admin.html")


@app.route("/css/<path:filename>")
def serve_css(filename):
    return send_from_directory(os.path.join(ROOT, "css"), filename)


@app.route("/script.js")
def serve_js():
    return send_from_directory(ROOT, "script.js")


@app.cli.command("create-admin")
def create_admin():
    """Interactively create an administrator account; no credentials are preconfigured."""
    username = click.prompt("Administrator username").strip()
    if not username:
        raise click.ClickException("Username cannot be empty")
    password = click.prompt("Administrator password", hide_input=True, confirmation_prompt=True)
    if len(password) < 12:
        raise click.ClickException("Administrator password must be at least 12 characters")
    conn = get_db_connection()
    try:
        conn.execute(
            "INSERT INTO admin_accounts (username, password_hash) VALUES (?, ?)",
            (username, generate_password_hash(password)),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        raise click.ClickException("That administrator username already exists")
    finally:
        conn.close()
    click.echo("Administrator account created.")


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", port=5000)
