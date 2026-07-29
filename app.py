from flask import Flask, request, jsonify, session, send_from_directory, render_template, send_file
from flask_cors import CORS
import sqlite3
import hashlib
import os
import json
from datetime import datetime

# Configure Flask to look for templates in the 'templates' folder
app = Flask(__name__, 
            template_folder='templates',  # Look for templates in templates folder
            static_folder='.',            # Serve static files from current directory
            static_url_path='')           # URL prefix for static files
app.secret_key = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-production')
CORS(app, supports_credentials=True)

# Enable debug mode
DEBUG = True

# Debug logger function
def debug_log(message, data=None):
    if DEBUG:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        safe_message = str(message).encode('ascii', 'replace').decode('ascii')
        print(f"\n[DEBUG {timestamp}] {safe_message}")
        if data:
            print(f"Data: {json.dumps(data, indent=2, default=str)}")
        print("-" * 50)

# Database helper functions
def get_db_connection():
    conn = sqlite3.connect('hospital.db')
    conn.row_factory = sqlite3.Row
    return conn

def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

def migrate_db(cursor):
    """Upgrade legacy database schema from the CLI version."""
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='appointments'")
    if not cursor.fetchone():
        return

    cursor.execute("PRAGMA table_info(appointments)")
    columns = {row[1] for row in cursor.fetchall()}

    if 'patient_id' in columns and 'status' in columns:
        return

    debug_log("Migrating legacy appointments table to web app schema...")
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS appointments_new (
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

    if 'phone' in columns:
        cursor.execute("""
            INSERT INTO appointments_new
            (patient_name, doctor_name, appointment_date, appointment_time, status)
            SELECT patient_name, doctor_name, appointment_date, appointment_time, 'pending'
            FROM appointments
        """)
    else:
        cursor.execute("""
            INSERT INTO appointments_new
            (id, patient_id, patient_name, patient_age, patient_gender,
             doctor_name, appointment_date, appointment_time, reason, status, created_at)
            SELECT id, patient_id, patient_name, patient_age, patient_gender,
                   doctor_name, appointment_date, appointment_time, reason,
                   COALESCE(status, 'pending'), created_at
            FROM appointments
        """)

    cursor.execute("DROP TABLE appointments")
    cursor.execute("ALTER TABLE appointments_new RENAME TO appointments")
    debug_log("Appointments table migration complete")

# Create all tables
def init_db():
    debug_log("Initializing database...")
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Create users table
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
    debug_log("Users table created/verified")
    
    # Create doctors table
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
    debug_log("Doctors table created/verified")
    
    # Create appointments table with status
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
    debug_log("Appointments table created/verified")

    migrate_db(cursor)
    
    # Insert sample doctors if table is empty
    cursor.execute("SELECT COUNT(*) FROM doctors")
    if cursor.fetchone()[0] == 0:
        debug_log("Inserting sample doctors...")
        sample_doctors = [
            ('Dr. Smith', 'Cardiologist', '123-456-7890', 'smith@hospital.com', 'Mon-Fri'),
            ('Dr. Kumar', 'Neurologist', '123-456-7891', 'kumar@hospital.com', 'Mon-Sat'),
            ('Dr. Priya', 'Pediatrician', '123-456-7892', 'priya@hospital.com', 'Tue-Sun')
        ]
        cursor.executemany(
            "INSERT INTO doctors (name, specialization, phone, email, available_days) VALUES (?, ?, ?, ?, ?)",
            sample_doctors
        )
        debug_log(f"Inserted {len(sample_doctors)} sample doctors")
    
    conn.commit()
    conn.close()
    debug_log("Database initialization complete!")

# Initialize database
init_db()

# ============== API Routes ==============

# User Registration
@app.route('/api/register', methods=['POST'])
def register():
    debug_log("Registration request received")
    try:
        data = request.get_json()
        debug_log("Registration data:", data)
        
        # Validate required fields
        required_fields = ['name', 'email', 'phone', 'password', 'confirmPassword']
        for field in required_fields:
            if not data.get(field):
                debug_log(f"Missing field: {field}")
                return jsonify({'success': False, 'message': f'Please fill {field} field'}), 400
        
        # Check if passwords match
        if data['password'] != data['confirmPassword']:
            debug_log("Password mismatch")
            return jsonify({'success': False, 'message': 'Passwords do not match'}), 400
        
        # Check if email already exists
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE email = ?", (data['email'],))
        existing_user = cursor.fetchone()
        if existing_user:
            debug_log(f"Email already registered: {data['email']}")
            conn.close()
            return jsonify({'success': False, 'message': 'Email already registered'}), 400
        
        # Hash password
        hashed_password = hash_password(data['password'])
        debug_log("Password hashed successfully")
        
        # Insert user
        cursor.execute("""
            INSERT INTO users (name, age, gender, phone, email, address, password)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            data['name'],
            data.get('age'),
            data.get('gender'),
            data['phone'],
            data['email'],
            data.get('address', ''),
            hashed_password
        ))
        conn.commit()
        user_id = cursor.lastrowid
        conn.close()
        
        debug_log(f"User registered successfully with ID: {user_id}")
        return jsonify({'success': True, 'message': 'Registration successful!'})
    
    except Exception as e:
        debug_log(f"Registration error: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

# User Login
@app.route('/api/login', methods=['POST'])
def login():
    debug_log("=" * 60)
    debug_log("🔐 LOGIN ATTEMPT")
    debug_log("=" * 60)
    
    try:
        data = request.get_json()
        debug_log("Login request data received:", data)
        
        if not data.get('email') or not data.get('password'):
            debug_log("❌ Missing email or password")
            return jsonify({'success': False, 'message': 'Please enter email and password'}), 400
        
        debug_log(f"📧 Attempting login for email: {data['email']}")
        
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE email = ?", (data['email'],))
        user = cursor.fetchone()
        conn.close()
        
        if user:
            debug_log("✅ User found in database:", dict(user))
            debug_log(f"🔑 Stored password hash: {user['password']}")
            debug_log(f"🔑 Provided password hash: {hash_password(data['password'])}")
            
            if user['password'] == hash_password(data['password']):
                # Login successful
                session['user_id'] = user['id']
                session['user_name'] = user['name']
                session['user_email'] = user['email']
                session['logged_in'] = True
                
                debug_log("✅ Login successful!")
                debug_log(f"👤 User session data: {dict(session)}")
                
                response_data = {
                    'success': True,
                    'message': 'Login successful!',
                    'user': {
                        'id': user['id'],
                        'name': user['name'],
                        'email': user['email'],
                        'phone': user['phone'],
                        'age': user['age'],
                        'gender': user['gender']
                    },
                    'session': {
                        'user_id': session['user_id'],
                        'user_name': session['user_name'],
                        'user_email': session['user_email'],
                        'logged_in': session['logged_in']
                    }
                }
                debug_log("📤 Response data:", response_data)
                return jsonify(response_data)
            else:
                debug_log("❌ Password mismatch")
                return jsonify({'success': False, 'message': 'Invalid password'}), 401
        else:
            debug_log(f"❌ User not found with email: {data['email']}")
            return jsonify({'success': False, 'message': 'User not found'}), 401
    
    except Exception as e:
        debug_log(f"❌ Login error: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

# Get session debug info
@app.route('/api/debug/session', methods=['GET'])
def debug_session():
    debug_log("Session debug requested")
    session_data = {
        'session_keys': list(session.keys()),
        'session_data': dict(session),
        'is_logged_in': session.get('logged_in', False),
        'user_id': session.get('user_id'),
        'user_name': session.get('user_name'),
        'user_email': session.get('user_email')
    }
    debug_log("Session data:", session_data)
    return jsonify(session_data)

# Get all doctors
@app.route('/api/doctors', methods=['GET'])
def get_doctors():
    debug_log("Fetching doctors list")
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT id, name, specialization FROM doctors")
        doctors = cursor.fetchall()
        conn.close()
        
        doctors_list = [dict(doctor) for doctor in doctors]
        debug_log(f"Found {len(doctors_list)} doctors:", doctors_list)
        
        return jsonify({
            'success': True,
            'doctors': doctors_list
        })
    
    except Exception as e:
        debug_log(f"Error fetching doctors: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

# Add a new doctor (admin)
@app.route('/api/doctors', methods=['POST'])
def add_doctor():
    debug_log("Adding new doctor")
    try:
        data = request.get_json()
        debug_log("Doctor data:", data)
        
        required_fields = ['name', 'specialization', 'phone', 'email']
        for field in required_fields:
            if not data.get(field):
                return jsonify({'success': False, 'message': f'Please provide {field}'}), 400
        
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO doctors (name, specialization, phone, email, available_days)
            VALUES (?, ?, ?, ?, ?)
        """, (
            data['name'],
            data['specialization'],
            data['phone'],
            data['email'],
            data.get('available_days', 'Mon-Fri')
        ))
        conn.commit()
        doctor_id = cursor.lastrowid
        conn.close()
        
        debug_log(f"Doctor added with ID: {doctor_id}")
        return jsonify({'success': True, 'message': 'Doctor added successfully!'})
    
    except Exception as e:
        debug_log(f"Error adding doctor: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

# Book appointment
@app.route('/api/appointments', methods=['POST'])
def book_appointment():
    debug_log("Booking appointment")
    try:
        data = request.get_json()
        debug_log("Appointment data:", data)
        
        # Validate required fields
        required_fields = ['patient', 'doctor', 'date', 'time']
        for field in required_fields:
            if not data.get(field):
                debug_log(f"Missing field: {field}")
                return jsonify({'success': False, 'message': f'Please fill {field} field'}), 400
        
        # Get patient info
        patient_name = data.get('patient')
        patient_age = data.get('age')
        patient_gender = data.get('gender')
        doctor_name = data.get('doctor')
        date = data.get('date')
        time = data.get('time')
        reason = data.get('reason', '')
        
        # Check if appointment slot is available
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM appointments 
            WHERE doctor_name = ? AND appointment_date = ? AND appointment_time = ?
        """, (doctor_name, date, time))
        existing = cursor.fetchone()
        
        if existing:
            debug_log("Slot already booked:", dict(existing))
            conn.close()
            return jsonify({
                'success': False,
                'message': 'This time slot is already booked for this doctor'
            }), 400
        
        # Insert appointment
        patient_id = session.get('user_id') or data.get('patient_id')
        debug_log(f"Patient ID: {patient_id}")
        
        cursor.execute("""
            INSERT INTO appointments 
            (patient_id, patient_name, patient_age, patient_gender, doctor_name, 
             appointment_date, appointment_time, reason, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            patient_id,
            patient_name,
            patient_age,
            patient_gender,
            doctor_name,
            date,
            time,
            reason,
            'pending'
        ))
        conn.commit()
        appointment_id = cursor.lastrowid
        conn.close()
        
        debug_log(f"Appointment booked with ID: {appointment_id}")
        return jsonify({'success': True, 'message': 'Appointment booked successfully!'})
    
    except Exception as e:
        debug_log(f"Error booking appointment: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

# Get appointments for a patient
@app.route('/api/appointments/patient/<int:patient_id>', methods=['GET'])
def get_patient_appointments(patient_id):
    debug_log(f"Fetching appointments for patient ID: {patient_id}")
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM appointments 
            WHERE patient_id = ? 
            ORDER BY appointment_date DESC, appointment_time DESC
        """, (patient_id,))
        appointments = cursor.fetchall()
        conn.close()
        
        appointments_list = [dict(app) for app in appointments]
        debug_log(f"Found {len(appointments_list)} appointments")
        
        return jsonify({
            'success': True,
            'appointments': appointments_list
        })
    
    except Exception as e:
        debug_log(f"Error fetching patient appointments: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

# Get all appointments (admin)
@app.route('/api/appointments/all', methods=['GET'])
def get_all_appointments():
    debug_log("Fetching all appointments")
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM appointments 
            ORDER BY appointment_date DESC, appointment_time DESC
        """)
        appointments = cursor.fetchall()
        conn.close()
        
        appointments_list = [dict(app) for app in appointments]
        debug_log(f"Found {len(appointments_list)} total appointments")
        
        return jsonify({
            'success': True,
            'appointments': appointments_list
        })
    
    except Exception as e:
        debug_log(f"Error fetching all appointments: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

# Update appointment status (admin)
@app.route('/api/appointments/<int:appointment_id>/status', methods=['PUT'])
def update_appointment_status(appointment_id):
    debug_log(f"Updating appointment status for ID: {appointment_id}")
    try:
        data = request.get_json()
        status = data.get('status')
        debug_log(f"New status: {status}")
        
        if status not in ['pending', 'confirmed', 'completed', 'cancelled']:
            debug_log(f"Invalid status: {status}")
            return jsonify({'success': False, 'message': 'Invalid status'}), 400
        
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE appointments SET status = ? WHERE id = ?
        """, (status, appointment_id))
        conn.commit()
        conn.close()
        
        debug_log(f"Appointment {appointment_id} status updated to {status}")
        return jsonify({'success': True, 'message': 'Appointment status updated'})
    
    except Exception as e:
        debug_log(f"Error updating appointment status: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

# Delete appointment (admin or patient)
@app.route('/api/appointments/<int:appointment_id>', methods=['DELETE'])
def delete_appointment(appointment_id):
    debug_log(f"Deleting appointment ID: {appointment_id}")
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM appointments WHERE id = ?", (appointment_id,))
        conn.commit()
        conn.close()
        
        debug_log(f"Appointment {appointment_id} deleted")
        return jsonify({'success': True, 'message': 'Appointment deleted successfully'})
    
    except Exception as e:
        debug_log(f"Error deleting appointment: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

# Get all patients (admin)
@app.route('/api/patients', methods=['GET'])
def get_all_patients():
    debug_log("Fetching all patients")
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT id, name, age, gender, phone, email, address FROM users")
        patients = cursor.fetchall()
        conn.close()
        
        patients_list = [dict(patient) for patient in patients]
        debug_log(f"Found {len(patients_list)} patients")
        
        return jsonify({
            'success': True,
            'patients': patients_list
        })
    
    except Exception as e:
        debug_log(f"Error fetching patients: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

# User logout
@app.route('/api/logout', methods=['POST'])
def logout():
    debug_log("Logout request received")
    debug_log("Session before logout:", dict(session))
    session.clear()
    debug_log("Session cleared")
    return jsonify({'success': True, 'message': 'Logged out successfully'})

# ============== Serve HTML Pages ==============

@app.route('/')
def home():
    debug_log("Home page requested")
    return render_template('index.html')

@app.route('/index')
def index():
    debug_log("Index page requested")
    return render_template('index.html')

@app.route('/index.html')
def index_html():
    debug_log("Index.html page requested")
    return render_template('index.html')

@app.route('/login')
def login_page():
    debug_log("Login page requested")
    return render_template('login.html')

@app.route('/login.html')
def login_html():
    debug_log("Login.html page requested")
    return render_template('login.html')

@app.route('/register')
def register_page():
    debug_log("Register page requested")
    return render_template('register.html')

@app.route('/register.html')
def register_html():
    debug_log("Register.html page requested")
    return render_template('register.html')

@app.route('/appointment')
def appointment_page():
    debug_log("Appointment page requested")
    return render_template('appointment.html')

@app.route('/appointment.html')
def appointment_html():
    debug_log("Appointment.html page requested")
    return render_template('appointment.html')

@app.route('/admin')
def admin_page():
    debug_log("Admin page requested")
    return render_template('admin.html')

@app.route('/admin.html')
def admin_html():
    debug_log("Admin.html page requested")
    return render_template('admin.html')

@app.route('/patient')
def patient_page():
    debug_log("Patient page requested")
    return render_template('patient.html')

@app.route('/patient.html')
def patient_html():
    debug_log("Patient.html page requested")
    return render_template('patient.html')

# ============== Serve Static Files ==============

@app.route('/css/<path:filename>')
def serve_css(filename):
    debug_log(f"Serving CSS: {filename}")
    return send_from_directory('css', filename)

@app.route('/script.js')
def serve_js():
    debug_log("Serving JavaScript file")
    return send_file('script.js')

# ============== Debug endpoint to view database ==============

@app.route('/api/debug/database', methods=['GET'])
def debug_database():
    debug_log("Database debug requested")
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Get all tables
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = cursor.fetchall()
        
        result = {
            'tables': [],
            'data': {}
        }
        
        for table in tables:
            table_name = table[0]
            cursor.execute(f"SELECT * FROM {table_name}")
            rows = cursor.fetchall()
            result['tables'].append(table_name)
            result['data'][table_name] = [dict(row) for row in rows]
        
        conn.close()
        debug_log("Database debug data:", result)
        return jsonify(result)
    
    except Exception as e:
        debug_log(f"Database debug error: {str(e)}")
        return jsonify({'error': str(e)}), 500

# ============== Run the App ==============

if __name__ == '__main__':
    debug_log("=" * 60)
    debug_log("🚀 STARTING PATIENT APPOINTMENT SYSTEM")
    debug_log("=" * 60)
    debug_log(f"📁 Template folder: templates")
    debug_log(f"📁 Static folder: .")
    debug_log(f"🔧 Debug mode: {DEBUG}")
    debug_log(f"🔑 Secret key: {'*' * 10}")
    debug_log("=" * 60)
    app.run(debug=True, port=5000)