import os
import hashlib
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from click.testing import CliRunner


_test_directory = tempfile.TemporaryDirectory()
os.environ["DATABASE_PATH"] = os.path.join(_test_directory.name, "test-hospital.db")

import app as system


class AppointmentApplicationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        system.app.config.update(TESTING=True)
        system.app.secret_key = "isolated-test-session-key"

    def setUp(self):
        self.patient = system.app.test_client()
        self.admin = system.app.test_client()
        conn = system.get_db_connection()
        conn.execute("DELETE FROM admin_notifications")
        conn.execute("DELETE FROM patient_notifications")
        conn.execute("DELETE FROM billing_records")
        conn.execute("DELETE FROM appointment_reschedules")
        conn.execute("DELETE FROM emergency_cases")
        conn.execute("DELETE FROM appointment_events")
        conn.execute("DELETE FROM appointment_alternatives")
        conn.execute("DELETE FROM appointment_preferences")
        conn.execute("DELETE FROM doctor_blockouts")
        conn.execute("DELETE FROM appointments")
        conn.execute("DELETE FROM doctors")
        conn.execute("DELETE FROM users")
        conn.execute("DELETE FROM admin_accounts")
        conn.execute(
            "INSERT INTO admin_accounts (username, password_hash) VALUES (?, ?)",
            ("test-admin", system.generate_password_hash("test-admin-password-123")),
        )
        conn.commit()
        conn.close()

    def register_patient(self, email="patient@example.test"):
        response = self.patient.post("/api/register", json={
            "name": "Test Patient",
            "email": email,
            "phone": "5550100",
            "password": "test-patient-password",
            "confirmPassword": "test-patient-password",
            "age": 35,
            "gender": "Other",
        })
        self.assertEqual(response.status_code, 200, response.json)
        return response

    def login_patient(self, email="patient@example.test"):
        response = self.patient.post("/api/login", json={
            "email": email, "password": "test-patient-password"
        })
        self.assertEqual(response.status_code, 200, response.json)

    def login_admin(self):
        response = self.admin.post("/api/admin/login", json={
            "username": "test-admin", "password": "test-admin-password-123"
        })
        self.assertEqual(response.status_code, 200, response.json)

    def create_doctor(self):
        self.login_admin()
        response = self.admin.post("/api/doctors", json={
            "name": "Existing Directory Doctor",
            "specialization": "General Practice",
            "phone": "5550199",
            "email": "doctor@example.test",
            "available_days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
            "start_time": "09:00",
            "end_time": "17:00",
            "is_available": True,
        })
        self.assertEqual(response.status_code, 201, response.json)
        return response.json["doctor_id"]

    def future_date(self, days_ahead):
        return (date.today() + timedelta(days=days_ahead)).isoformat()

    def test_patient_registration_login_logout_and_role_boundaries(self):
        self.register_patient()
        conn = system.get_db_connection()
        stored = conn.execute("SELECT password FROM users").fetchone()["password"]
        conn.close()
        self.assertTrue(stored.startswith(("scrypt:", "pbkdf2:")))

        self.login_patient()
        patient_page = self.patient.get("/patient")
        self.assertEqual(patient_page.status_code, 200)
        self.assertIn(b'id="patientNotificationsToggle"', patient_page.data)
        self.assertIn(b'id="patientNotificationsPanel"', patient_page.data)
        self.assertEqual(self.patient.get("/admin").status_code, 403)
        self.assertIn(self.patient.get("/templates/admin.html").status_code, (403, 404))
        self.assertEqual(self.patient.get("/api/appointments/all").status_code, 403)
        self.assertEqual(self.patient.get("/api/patients").status_code, 403)
        self.assertEqual(self.patient.post("/api/doctors", json={}).status_code, 403)

        self.assertEqual(self.patient.post("/api/logout").status_code, 200)
        self.assertEqual(self.patient.get("/api/profile").status_code, 401)

    def test_registration_sets_a_new_password_and_checks_confirmation(self):
        registration = {
            "name": "New Patient",
            "email": "new-patient@example.test",
            "phone": "5550108",
            "password": "brand-new-password",
            "confirmPassword": "different-password",
        }
        mismatch = self.patient.post("/api/register", json=registration)
        self.assertEqual(mismatch.status_code, 400)
        self.assertEqual(
            mismatch.json["message"],
            "The new password and confirmation must match",
        )

        conn = system.get_db_connection()
        user_count = conn.execute(
            "SELECT COUNT(*) FROM users WHERE email = ?",
            (registration["email"],),
        ).fetchone()[0]
        conn.close()
        self.assertEqual(user_count, 0)

        registration["confirmPassword"] = registration["password"]
        created = self.patient.post("/api/register", json=registration)
        self.assertEqual(created.status_code, 200, created.json)
        login = self.patient.post("/api/login", json={
            "email": registration["email"],
            "password": registration["password"],
        })
        self.assertEqual(login.status_code, 200, login.json)

    def test_admin_login_is_separate_and_patient_page_is_forbidden(self):
        self.assertEqual(self.patient.get("/admin").status_code, 302)
        self.assertEqual(self.patient.get("/admin-login").status_code, 200)
        css_response = self.patient.get("/css/style.css")
        script_response = self.patient.get("/script.js")
        self.assertEqual(css_response.status_code, 200)
        self.assertEqual(script_response.status_code, 200)
        css_response.close()
        script_response.close()
        self.assertEqual(self.patient.get("/templates/admin.html").status_code, 404)
        self.assertEqual(self.patient.get("/index.html").status_code, 200)
        self.login_admin()
        self.assertEqual(self.admin.get("/admin").status_code, 200)
        self.assertEqual(self.admin.get("/patient").status_code, 403)
        self.assertEqual(self.admin.get("/api/profile").status_code, 403)
        self.admin.post("/api/logout")
        self.assertEqual(self.admin.get("/api/appointments/all").status_code, 401)

    def test_legacy_patient_password_upgrades_and_profile_changes_persist(self):
        conn = system.get_db_connection()
        conn.execute("""
            INSERT INTO users (name, phone, email, password)
            VALUES (?, ?, ?, ?)
        """, (
            "Legacy Patient", "5550101", "legacy@example.test",
            hashlib.sha256("legacy-password".encode()).hexdigest(),
        ))
        conn.commit()
        conn.close()
        response = self.patient.post("/api/login", json={
            "email": "legacy@example.test", "password": "legacy-password"
        })
        self.assertEqual(response.status_code, 200, response.json)
        conn = system.get_db_connection()
        stored = conn.execute(
            "SELECT password FROM users WHERE email = ?", ("legacy@example.test",)
        ).fetchone()["password"]
        conn.close()
        self.assertTrue(stored.startswith(("scrypt:", "pbkdf2:")))

        updated = self.patient.put("/api/profile", json={
            "name": "Updated Patient", "age": 0, "gender": "Other",
            "phone": "5550102", "address": "New address",
        })
        self.assertEqual(updated.status_code, 200, updated.json)
        self.assertEqual(updated.json["profile"]["age"], 0)
        self.assertEqual(updated.json["profile"]["email"], "legacy@example.test")

    def test_manual_admin_creation_uses_password_hash_and_has_no_default_account(self):
        conn = system.get_db_connection()
        conn.execute("DELETE FROM admin_accounts")
        conn.commit()
        conn.close()
        runner = CliRunner()
        result = runner.invoke(
            system.app.cli,
            ["create-admin"],
            input="first-admin\nA-long-manual-password-123!\nA-long-manual-password-123!\n",
        )
        self.assertEqual(result.exit_code, 0, result.output)
        conn = system.get_db_connection()
        admin = conn.execute(
            "SELECT username, password_hash FROM admin_accounts WHERE username = ?",
            ("first-admin",),
        ).fetchone()
        conn.close()
        self.assertEqual(admin["username"], "first-admin")
        self.assertNotEqual(admin["password_hash"], "A-long-manual-password-123!")
        self.assertTrue(admin["password_hash"].startswith(("scrypt:", "pbkdf2:")))

    def test_legacy_appointment_migration_preserves_existing_fields(self):
        legacy_path = os.path.join(_test_directory.name, "legacy-hospital.db")
        conn = sqlite3.connect(legacy_path)
        conn.execute("""
            CREATE TABLE doctors (
                id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
                specialization TEXT, phone TEXT, email TEXT, available_days TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE appointments (
                id INTEGER PRIMARY KEY AUTOINCREMENT, patient_name TEXT, phone TEXT,
                doctor_name TEXT, appointment_date TEXT, appointment_time TEXT
            )
        """)
        conn.execute("""
            INSERT INTO doctors (name, specialization)
            VALUES ('Existing Doctor', 'Existing Specialization')
        """)
        conn.execute("""
            INSERT INTO appointments
            (patient_name, phone, doctor_name, appointment_date, appointment_time)
            VALUES ('Existing Patient', '5550103', 'Existing Doctor', ?, '10:00')
        """, (self.future_date(2),))
        conn.commit()
        conn.close()
        original_path = system.DATABASE_PATH
        try:
            system.DATABASE_PATH = legacy_path
            system.init_db()
            conn = system.get_db_connection()
            appointment = conn.execute("SELECT * FROM appointments").fetchone()
            preference = conn.execute("SELECT * FROM appointment_preferences").fetchone()
            self.assertEqual(appointment["patient_name"], "Existing Patient")
            self.assertEqual(appointment["phone"], "5550103")
            self.assertEqual(appointment["status"], "pending")
            self.assertEqual(appointment["request_type"], "standard")
            self.assertEqual(appointment["doctor_id"], 1)
            self.assertEqual(preference["slot_time"], "10:00")
            conn.close()
        finally:
            system.DATABASE_PATH = original_path

    def test_existing_patient_notifications_migrate_without_data_loss(self):
        legacy_path = os.path.join(_test_directory.name, "legacy-notifications.db")
        conn = sqlite3.connect(legacy_path)
        conn.execute("""
            CREATE TABLE patient_notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id INTEGER NOT NULL,
                appointment_id INTEGER,
                emergency_id INTEGER,
                message TEXT NOT NULL,
                read_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            INSERT INTO patient_notifications (patient_id, message)
            VALUES (17, 'Existing notification')
        """)
        conn.commit()
        conn.close()
        original_path = system.DATABASE_PATH
        try:
            system.DATABASE_PATH = legacy_path
            system.init_db()
            conn = system.get_db_connection()
            notification = conn.execute(
                "SELECT patient_id, message, notification_type, bill_id "
                "FROM patient_notifications"
            ).fetchone()
            conn.close()
            self.assertEqual(notification["patient_id"], 17)
            self.assertEqual(notification["message"], "Existing notification")
            self.assertEqual(notification["notification_type"], "general")
            self.assertIsNone(notification["bill_id"])
        finally:
            system.DATABASE_PATH = original_path

    def test_request_approval_contention_rejection_and_cancellation(self):
        self.register_patient()
        self.login_patient()
        doctor_id = self.create_doctor()
        date_a, date_b, date_c = self.future_date(2), self.future_date(3), self.future_date(4)
        times = [("10:00"), ("11:00"), ("12:00")]

        available = self.patient.get(
            f"/api/doctors/{doctor_id}/availability?date={date_a}"
        ).json["slots"]
        self.assertIn(times[0], available)

        request_a = self.patient.post("/api/appointments", json={
            "doctor_id": doctor_id,
            "slots": [
                {"date": date_a, "time": times[0]},
                {"date": date_b, "time": times[1]},
                {"date": date_c, "time": times[2]},
            ],
        })
        self.assertEqual(request_a.status_code, 201, request_a.json)
        appointment_a = request_a.json["appointment_id"]
        patient_approval_attempt = self.patient.post(
            f"/api/appointments/{appointment_a}/approve", json={"preference_id": 1}
        )
        self.assertEqual(patient_approval_attempt.status_code, 403)

        self.patient.post("/api/logout")
        self.register_patient("another@example.test")
        self.login_patient("another@example.test")
        request_b = self.patient.post("/api/appointments", json={
            "doctor_id": doctor_id,
            "slots": [
                {"date": date_a, "time": times[0]},
                {"date": date_b, "time": "13:00"},
            ],
        })
        self.assertEqual(request_b.status_code, 201, request_b.json)
        appointment_b = request_b.json["appointment_id"]

        self.login_admin()
        admin_rows = self.admin.get("/api/appointments/all").json["appointments"]
        request_a_row = next(row for row in admin_rows if row["id"] == appointment_a)
        self.assertEqual(len(request_a_row["preferences"]), 3)
        selected_preference = request_a_row["preferences"][0]["id"]
        approved = self.admin.post(
            f"/api/appointments/{appointment_a}/approve",
            json={"preference_id": selected_preference},
        )
        self.assertEqual(approved.status_code, 200, approved.json)

        refreshed = self.admin.get("/api/appointments/all").json["appointments"]
        row_a = next(row for row in refreshed if row["id"] == appointment_a)
        row_b = next(row for row in refreshed if row["id"] == appointment_b)
        self.assertEqual(row_a["status"], "confirmed")
        self.assertEqual(row_a["appointment_date"], date_a)
        self.assertEqual(row_a["appointment_time"], times[0])

        unselected = self.patient.get(
            f"/api/doctors/{doctor_id}/availability?date={date_b}"
        ).json["slots"]
        self.assertIn(times[1], unselected)
        conflict = self.admin.post(
            f"/api/appointments/{appointment_b}/approve",
            json={"preference_id": row_b["preferences"][0]["id"]},
        )
        self.assertEqual(conflict.status_code, 409)

        self.patient.post("/api/logout")
        self.login_patient()
        cancellation = self.patient.post(f"/api/appointments/{appointment_a}/cancel")
        self.assertEqual(cancellation.status_code, 200, cancellation.json)
        released = self.patient.get(
            f"/api/doctors/{doctor_id}/availability?date={date_a}"
        ).json["slots"]
        self.assertIn(times[0], released)

        self.login_admin()
        rejected = self.admin.post(f"/api/appointments/{appointment_b}/reject", json={})
        self.assertEqual(rejected.status_code, 200, rejected.json)
        self.assertEqual(
            self.patient.get(
                f"/api/doctors/{doctor_id}/availability?date={date_a}"
            ).json["slots"].count(times[0]),
            1,
        )
        conn = system.get_db_connection()
        status = conn.execute(
            "SELECT status FROM appointments WHERE id = ?", (appointment_b,)
        ).fetchone()["status"]
        conn.close()
        self.assertEqual(status, "rejected")

        completed_request = self.patient.post("/api/appointments", json={
            "doctor_id": doctor_id,
            "slots": [
                {"date": date_c, "time": "14:00"},
                {"date": date_b, "time": "15:00"},
            ],
        })
        self.assertEqual(completed_request.status_code, 201, completed_request.json)
        completed_id = completed_request.json["appointment_id"]
        self.login_admin()
        completed_row = next(
            item for item in self.admin.get("/api/appointments/all").json["appointments"]
            if item["id"] == completed_id
        )
        self.assertEqual(self.admin.post(
            f"/api/appointments/{completed_id}/approve",
            json={"preference_id": completed_row["preferences"][0]["id"]},
        ).status_code, 200)
        self.assertEqual(self.admin.put(
            f"/api/appointments/{completed_id}/status", json={"status": "completed"}
        ).status_code, 200)
        completed_slots = self.patient.get(
            f"/api/doctors/{doctor_id}/availability?date={date_c}"
        ).json["slots"]
        self.assertNotIn("14:00", completed_slots)

    def test_schedule_blockouts_and_invalid_preferences_are_enforced(self):
        self.register_patient()
        self.login_patient()
        doctor_id = self.create_doctor()
        blocked_date = self.future_date(5)
        self.login_admin()
        blocked = self.admin.post(f"/api/doctors/{doctor_id}/blockouts", json={
            "date": blocked_date, "start_time": "10:15", "end_time": "10:45",
            "reason": "Unavailable",
        })
        self.assertEqual(blocked.status_code, 201, blocked.json)
        self.login_patient()
        slots = self.patient.get(
            f"/api/doctors/{doctor_id}/availability?date={blocked_date}"
        ).json["slots"]
        self.assertNotIn("10:00", slots)
        self.assertNotIn("10:30", slots)
        self.assertIn("11:00", slots)
        invalid = self.patient.post("/api/appointments", json={
            "doctor_id": doctor_id,
            "slots": [
                {"date": blocked_date, "time": "10:00"},
                {"date": blocked_date, "time": "11:00"},
            ],
        })
        self.assertEqual(invalid.status_code, 409)
        too_few = self.patient.post("/api/appointments", json={
            "doctor_id": doctor_id,
            "slots": [{"date": blocked_date, "time": "11:00"}],
        })
        self.assertEqual(too_few.status_code, 400)

    def test_concurrent_admin_approvals_cannot_confirm_the_same_slot(self):
        self.register_patient()
        self.login_patient()
        doctor_id = self.create_doctor()
        shared_date = self.future_date(6)
        requests = []
        for email in ("race-one@example.test", "race-two@example.test"):
            client = system.app.test_client()
            client.post("/api/register", json={
                "name": "Race Patient", "email": email, "phone": "5550110",
                "password": "test-patient-password",
                "confirmPassword": "test-patient-password",
            })
            client.post("/api/login", json={
                "email": email, "password": "test-patient-password",
            })
            response = client.post("/api/appointments", json={
                "doctor_id": doctor_id,
                "slots": [
                    {"date": shared_date, "time": "10:00"},
                    {"date": shared_date, "time": "11:00"},
                ],
            })
            self.assertEqual(response.status_code, 201, response.json)
            requests.append((response.json["appointment_id"], client))

        conn = system.get_db_connection()
        preferences = {
            row["appointment_id"]: row["id"]
            for row in conn.execute(
                "SELECT appointment_id, id FROM appointment_preferences "
                "WHERE preference_order = 1"
            ).fetchall()
        }
        conn.close()
        admin_clients = [system.app.test_client(), system.app.test_client()]
        for client in admin_clients:
            response = client.post("/api/admin/login", json={
                "username": "test-admin", "password": "test-admin-password-123",
            })
            self.assertEqual(response.status_code, 200)

        def approve(item):
            appointment_id, client = item
            response = client.post(
                f"/api/appointments/{appointment_id}/approve",
                json={"preference_id": preferences[appointment_id]},
            )
            return response.status_code

        approval_requests = [
            (requests[0][0], admin_clients[0]),
            (requests[1][0], admin_clients[1]),
        ]
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(approve, approval_requests))
        self.assertEqual(sorted(results), [200, 409])
        conn = system.get_db_connection()
        confirmed_count = conn.execute("""
            SELECT COUNT(*) FROM appointments
            WHERE doctor_id = ? AND appointment_date = ? AND appointment_time = '10:00'
              AND status IN ('confirmed', 'completed')
        """, (doctor_id, shared_date)).fetchone()[0]
        conn.close()
        self.assertEqual(confirmed_count, 1)

    def test_confirmed_appointment_gets_one_reminder_within_one_hour(self):
        now = system.datetime.now()
        due_time = now + timedelta(minutes=55)
        later_time = now + timedelta(hours=2)
        conn = system.get_db_connection()
        conn.execute("""
            INSERT INTO users (name, phone, email, password)
            VALUES ('Reminder Patient', '5550120', 'reminder@example.test', 'unused')
        """)
        patient_id = conn.execute(
            "SELECT id FROM users WHERE email = 'reminder@example.test'"
        ).fetchone()["id"]
        appointment_ids = {}
        for label, appointment_time, status in (
            ("due", due_time, "confirmed"),
            ("later", later_time, "confirmed"),
            ("pending", due_time, "pending"),
        ):
            cursor = conn.execute("""
                INSERT INTO appointments
                (patient_id, patient_name, doctor_name, appointment_date,
                 appointment_time, status)
                VALUES (?, 'Reminder Patient', 'Reminder Doctor', ?, ?, ?)
            """, (
                patient_id,
                appointment_time.date().isoformat(),
                appointment_time.strftime("%H:%M"),
                status,
            ))
            appointment_ids[label] = cursor.lastrowid
        conn.commit()
        conn.close()

        system.send_due_appointment_reminders(now)
        system.send_due_appointment_reminders(now)

        conn = system.get_db_connection()
        events = conn.execute("""
            SELECT appointment_id, message FROM appointment_events
            ORDER BY id
        """).fetchall()
        sent_at = conn.execute(
            "SELECT reminder_sent_at FROM appointments WHERE id = ?",
            (appointment_ids["due"],),
        ).fetchone()["reminder_sent_at"]
        reminder_notifications = conn.execute("""
            SELECT patient_id, appointment_id, notification_type, message
            FROM patient_notifications
            WHERE appointment_id = ?
        """, (appointment_ids["due"],)).fetchall()
        conn.close()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["appointment_id"], appointment_ids["due"])
        self.assertIn("Reminder Doctor", events[0]["message"])
        self.assertIsNotNone(sent_at)
        self.assertEqual(len(reminder_notifications), 1)
        self.assertEqual(reminder_notifications[0]["notification_type"], "appointment_reminder")
        self.assertIn("Reminder Doctor", reminder_notifications[0]["message"])
        self.assertIn("within one hour", reminder_notifications[0]["message"])

    def test_emergency_accept_reschedules_confirmed_appointments_once_and_notifies(self):
        self.register_patient()
        self.login_patient()
        doctor_id = self.create_doctor()
        appointment_date = self.future_date(8)
        for appointment_time in ("10:00", "10:30"):
            request = self.patient.post("/api/appointments", json={
                "doctor_id": doctor_id,
                "slots": [
                    {"date": appointment_date, "time": appointment_time},
                    {"date": self.future_date(9), "time": "12:00"},
                ],
            })
            if appointment_time == "10:00":
                appointment_id = request.json["appointment_id"]
            else:
                continue
        self.login_admin()
        row = next(
            item for item in self.admin.get("/api/appointments/all").json["appointments"]
            if item["id"] == appointment_id
        )
        self.assertEqual(self.admin.post(
            f"/api/appointments/{appointment_id}/approve",
            json={"preference_id": row["preferences"][0]["id"]},
        ).status_code, 200)
        emergency = self.admin.post("/api/emergency-cases", json={
            "description": "Unexpected trauma case",
            "doctor_id": doctor_id,
            "start_date": appointment_date,
            "start_time": "09:30",
        })
        self.assertEqual(emergency.status_code, 201, emergency.json)
        emergency_id = emergency.json["emergency_id"]
        accepted = self.admin.post(
            f"/api/emergency-cases/{emergency_id}/accept", json={}
        )
        self.assertEqual(accepted.status_code, 200, accepted.json)
        accepted_again = self.admin.post(
            f"/api/emergency-cases/{emergency_id}/accept", json={}
        )
        self.assertEqual(accepted_again.status_code, 409)

        conn = system.get_db_connection()
        appointment = conn.execute(
            "SELECT appointment_date, appointment_time, status FROM appointments WHERE id = ?",
            (appointment_id,),
        ).fetchone()
        history = conn.execute(
            "SELECT original_time, revised_time, notification_status "
            "FROM appointment_reschedules WHERE emergency_id = ?",
            (emergency_id,),
        ).fetchall()
        notification_count = conn.execute(
            "SELECT COUNT(*) FROM patient_notifications WHERE emergency_id = ?",
            (emergency_id,),
        ).fetchone()[0]
        conn.close()
        self.assertEqual(appointment["appointment_time"], "10:30")
        self.assertEqual(history[0]["original_time"], "10:00")
        self.assertEqual(history[0]["revised_time"], "10:30")
        self.assertEqual(history[0]["notification_status"], "generated")
        self.assertEqual(notification_count, 1)

        self.patient.post("/api/logout")
        self.login_patient()
        notifications = self.patient.get("/api/notifications/mine").json["notifications"]
        self.assertTrue(notifications)
        self.assertEqual(notifications[0]["notification_type"], "emergency_reschedule")
        self.assertIn("unexpected emergency case", notifications[0]["message"])
        self.assertIn("10:30", notifications[0]["message"])

    def test_billing_totals_status_isolation_duplicate_and_pdf(self):
        self.register_patient()
        self.login_patient()
        doctor_id = self.create_doctor()
        appointment_date = self.future_date(10)
        request = self.patient.post("/api/appointments", json={
            "doctor_id": doctor_id,
            "slots": [
                {"date": appointment_date, "time": "14:00"},
                {"date": self.future_date(11), "time": "14:30"},
            ],
        })
        appointment_id = request.json["appointment_id"]
        self.login_admin()
        row = next(
            item for item in self.admin.get("/api/appointments/all").json["appointments"]
            if item["id"] == appointment_id
        )
        self.assertEqual(self.admin.post(
            f"/api/appointments/{appointment_id}/approve",
            json={"preference_id": row["preferences"][0]["id"]},
        ).status_code, 200)
        self.assertEqual(self.admin.put(
            f"/api/appointments/{appointment_id}/status",
            json={"status": "completed"},
        ).status_code, 200)

        conn = system.get_db_connection()
        patient_id = conn.execute(
            "SELECT id FROM users WHERE email = 'patient@example.test'"
        ).fetchone()["id"]
        conn.close()
        generated = self.admin.post("/api/bills", json={
            "patient_id": patient_id,
            "appointment_id": appointment_id,
            "consultation_fee": "125.50",
            "additional_charges": "24.50",
        })
        self.assertEqual(generated.status_code, 201, generated.json)
        duplicate = self.admin.post("/api/bills", json={
            "patient_id": patient_id,
            "appointment_id": appointment_id,
            "consultation_fee": 125.50,
            "additional_charges": 24.50,
        })
        self.assertEqual(duplicate.status_code, 409)
        bill_id = generated.json["bill_id"]
        updated = self.admin.put(
            f"/api/bills/{bill_id}",
            json={"payment_status": "Paid"},
        )
        self.assertEqual(updated.status_code, 200, updated.json)

        self.patient.post("/api/logout")
        self.register_patient("other-billing@example.test")
        self.login_patient("other-billing@example.test")
        self.assertEqual(self.patient.get(f"/api/bills/{bill_id}").status_code, 403)
        self.assertEqual(
            self.patient.get(f"/api/bills/{bill_id}/pdf").status_code,
            403,
        )

        self.patient.post("/api/logout")
        self.login_patient()
        bills = self.patient.get("/api/bills").json["bills"]
        self.assertEqual(len(bills), 1)
        self.assertEqual(bills[0]["total_amount"], 150.0)
        self.assertEqual(bills[0]["payment_status"], "Paid")
        notifications = self.patient.get("/api/notifications/mine").json["notifications"]
        billing_notifications = [
            item for item in notifications if item["notification_type"] == "billing"
        ]
        self.assertEqual(len(billing_notifications), 2)
        self.assertTrue(any("bill has been generated" in item["message"] for item in billing_notifications))
        self.assertTrue(any("updated to Paid" in item["message"] for item in billing_notifications))
        pdf = self.patient.get(f"/api/bills/{bill_id}/pdf")
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf.mimetype, "application/pdf")
        self.assertTrue(pdf.data.startswith(b"%PDF"))

    def test_admin_dashboard_exposes_availability_and_emergency_actions(self):
        self.login_admin()
        page = self.admin.get("/admin")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b'id="adminNotificationsToggle"', page.data)
        self.assertIn(b'id="adminNotificationsPanel"', page.data)
        self.assertIn(b'href="#availability-blocks"', page.data)
        self.assertIn(b'href="#emergency-management"', page.data)
        self.assertIn(b'id="blockoutForm"', page.data)
        self.assertIn(b'id="emergencyForm"', page.data)

    def test_patient_emergency_appointment_is_first_in_admin_queue(self):
        self.register_patient()
        self.login_patient()
        doctor_id = self.create_doctor()
        dates = [self.future_date(13), self.future_date(14)]
        standard = self.patient.post("/api/appointments", json={
            "doctor_id": doctor_id,
            "slots": [
                {"date": dates[0], "time": "10:00"},
                {"date": dates[1], "time": "10:00"},
            ],
        })
        self.assertEqual(standard.status_code, 201, standard.json)
        emergency = self.patient.post("/api/appointments", json={
            "doctor_id": doctor_id,
            "request_type": "emergency",
            "slots": [],
            "reason": "Urgent medical concern",
        })
        self.assertEqual(emergency.status_code, 201, emergency.json)
        invalid = self.patient.post("/api/appointments", json={
            "doctor_id": doctor_id,
            "request_type": "urgent-override",
            "slots": [
                {"date": dates[1], "time": "12:00"},
                {"date": dates[0], "time": "12:00"},
            ],
        })
        self.assertEqual(invalid.status_code, 400)
        mine = self.patient.get("/api/appointments/mine").json["appointments"]
        emergency_record = next(item for item in mine if item["id"] == emergency.json["appointment_id"])
        self.assertEqual(emergency_record["request_type"], "emergency")
        self.assertEqual(len(emergency_record["preferences"]), 1)
        emergency_preference = emergency_record["preferences"][0]
        self.assertEqual(
            emergency.json["emergency_slot"],
            {
                "date": emergency_preference["slot_date"],
                "time": emergency_preference["slot_time"],
            },
        )
        selected_time = system.datetime.combine(
            system.date.fromisoformat(emergency_preference["slot_date"]),
            system.time.fromisoformat(emergency_preference["slot_time"]),
        )
        self.assertGreaterEqual(
            selected_time,
            system.datetime.now() + timedelta(minutes=30),
        )
        self.assertEqual(self.patient.get("/api/notifications/admin").status_code, 403)

        self.login_admin()
        admin_notifications = self.admin.get("/api/notifications/admin").json["notifications"]
        self.assertEqual(len(admin_notifications), 1)
        self.assertEqual(admin_notifications[0]["notification_type"], "emergency_appointment")
        self.assertEqual(self.admin.post(
            "/api/notifications/admin/{}/read".format(admin_notifications[0]["id"])
        ).status_code, 200)
        queue = self.admin.get("/api/appointments/all").json["appointments"]
        self.assertEqual(queue[0]["id"], emergency.json["appointment_id"])
        self.assertEqual(queue[0]["request_type"], "emergency")
        self.assertEqual(queue[1]["id"], standard.json["appointment_id"])
        accepted = self.admin.post(
            "/api/appointments/{}/approve".format(emergency.json["appointment_id"]),
            json={"preference_id": emergency_preference["id"]},
        )
        self.assertEqual(accepted.status_code, 200, accepted.json)
        rejected = self.admin.post(
            "/api/appointments/{}/reject".format(standard.json["appointment_id"]),
            json={},
        )
        self.assertEqual(rejected.status_code, 200, rejected.json)
        patient_notifications = self.patient.get("/api/notifications/mine").json["notifications"]
        self.assertEqual(len(patient_notifications), 2)
        self.assertTrue(any("accepted" in item["message"] for item in patient_notifications))
        rejected_notification = next(
            item for item in patient_notifications if "rejected" in item["message"]
        )
        self.assertEqual(rejected_notification["notification_type"], "appointment_status")
        self.assertEqual(self.patient.post(
            "/api/notifications/mine/{}/read".format(rejected_notification["id"])
        ).status_code, 200)
        other_patient = system.app.test_client()
        other_patient.post("/api/register", json={
            "name": "Other Patient",
            "email": "other-notifications@example.test",
            "phone": "5550198",
            "password": "other-patient-password",
            "confirmPassword": "other-patient-password",
        })
        other_patient.post("/api/login", json={
            "email": "other-notifications@example.test",
            "password": "other-patient-password",
        })
        self.assertEqual(
            other_patient.get("/api/notifications/mine").json["notifications"],
            [],
        )
        self.assertEqual(other_patient.post(
            "/api/notifications/mine/{}/read".format(rejected_notification["id"])
        ).status_code, 404)

    def test_emergency_with_unconfigured_doctor_schedule_is_reported_not_crashed(self):
        self.register_patient()
        self.login_admin()
        conn = system.get_db_connection()
        cursor = conn.execute("""
            INSERT INTO doctors (name, specialization, available_days, is_available, is_active)
            VALUES ('Unscheduled Doctor', 'General Practice', NULL, 1, 1)
        """)
        doctor_id = cursor.lastrowid
        patient_id = conn.execute(
            "SELECT id FROM users WHERE email = 'patient@example.test'"
        ).fetchone()["id"]
        appointment_date = self.future_date(12)
        appointment = conn.execute("""
            INSERT INTO appointments
            (patient_id, patient_name, doctor_id, doctor_name, appointment_date,
             appointment_time, status)
            VALUES (?, 'Test Patient', ?, 'Unscheduled Doctor', ?, '10:00', 'confirmed')
        """, (patient_id, doctor_id, appointment_date))
        appointment_id = appointment.lastrowid
        conn.commit()
        conn.close()
        emergency = self.admin.post("/api/emergency-cases", json={
            "description": "Unscheduled doctor emergency",
            "doctor_id": doctor_id,
            "start_date": appointment_date,
            "start_time": "09:00",
        })
        self.assertEqual(emergency.status_code, 201, emergency.json)
        response = self.admin.post(
            f"/api/emergency-cases/{emergency.json['emergency_id']}/accept",
            json={},
        )
        self.assertEqual(response.status_code, 200, response.json)
        self.assertTrue(response.json["conflicts"])
        conn = system.get_db_connection()
        appointment = conn.execute(
            "SELECT appointment_time FROM appointments WHERE id = ?", (appointment_id,)
        ).fetchone()
        conn.close()
        self.assertEqual(appointment["appointment_time"], "10:00")


if __name__ == "__main__":
    unittest.main()
