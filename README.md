# MediQue Appointment Booking System

MediQue is a Flask application backed by a local SQLite database. It provides
separate patient and administrator sign-in, doctor schedules, appointment
requests with preferred slots, and administrator approval.

## Requirements

- Python 3.10 or later
- Dependencies listed in `requirements.txt`

## Install and run

Open PowerShell in the `Medique` project directory:

```powershell
python -m pip install -r requirements.txt
$env:SECRET_KEY = (python -c "import secrets; print(secrets.token_hex(32))")
python app.py
```

Open `http://127.0.0.1:5000` in a browser. Keep the same `SECRET_KEY` when
restarting the server so existing sessions remain valid. For persistent use,
store the key in your environment rather than generating a new key each run.

## Accounts and sign-in

- Patients can register at `/register` and sign in at `/login`.
- Administrators sign in at `/admin-login`.
- To create an administrator manually when needed, run
  `python -m flask --app app create-admin` from this directory. The command
  securely prompts for the username and password; there is no hardcoded
  default administrator credential.
- This local database currently has demo accounts with the email addresses
  `patient@medique.com` and `admin@medique.com`. Their generated passwords are
  not stored in this README or source code.

## Database

The application uses `hospital.db` in this project directory by default.
Set `DATABASE_PATH` to use another SQLite file. At startup, the application
adds required schema elements and indexes without replacing existing patient,
doctor, or appointment records.

## Patient notifications

After the first web request, a background scheduler checks confirmed
appointments once per minute and records a single reminder notification when
an appointment is within one hour. Reminder events are stored with appointment
history and appear on the patient's dashboard. Patients can enable browser
desktop notifications from that page; the dashboard must remain open for
desktop alerts to appear. No email, SMS, or third-party push service is
configured.

The separate `database.db` file is not used by the Flask application.

## Tests

Run the application tests with:

```powershell
python -m unittest discover -s tests -v
```

The tests use a temporary SQLite database and cover authentication, role
restrictions, appointment approval, scheduling constraints, legacy database
migration, and concurrent slot approval.
