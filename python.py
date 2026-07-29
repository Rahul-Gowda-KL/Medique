import sqlite3

# Connect to SQLite database
conn = sqlite3.connect("hospital.db")
cursor = conn.cursor()

# Create appointments table
cursor.execute("""
CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_name TEXT,
    phone TEXT,
    doctor_name TEXT,
    appointment_date TEXT,
    appointment_time TEXT
)
""")
conn.commit()

# Function to book appointment
def book_appointment():
    patient = input("Enter Patient Name: ")
    phone = input("Enter Phone Number: ")
    doctor = input("Enter Doctor Name: ")
    date = input("Enter Appointment Date (YYYY-MM-DD): ")
    time = input("Enter Appointment Time (HH:MM): ")

    cursor.execute("""
    INSERT INTO appointments
    (patient_name, phone, doctor_name, appointment_date, appointment_time)
    VALUES (?, ?, ?, ?, ?)
    """, (patient, phone, doctor, date, time))

    conn.commit()
    print("\nAppointment Booked Successfully!\n")

# Function to view appointments
def view_appointments():
    cursor.execute("SELECT * FROM appointments")
    records = cursor.fetchall()

    print("\nAppointments:")
    print("-" * 70)
    for row in records:
        print(row)
    print("-" * 70)

# Function to delete appointment
def delete_appointment():
    appointment_id = input("Enter Appointment ID to delete: ")

    cursor.execute(
        "DELETE FROM appointments WHERE id=?",
        (appointment_id,)
    )

    conn.commit()
    print("Appointment Deleted Successfully!")

# Main menu
while True:
    print("\n===== Patient Appointment System =====")
    print("1. Book Appointment")
    print("2. View Appointments")
    print("3. Delete Appointment")
    print("4. Exit")

    choice = input("Enter your choice: ")

    if choice == "1":
        book_appointment()
    elif choice == "2":
        view_appointments()
    elif choice == "3":
        delete_appointment()
    elif choice == "4":
        break
    else:
        print("Invalid Choice!")

conn.close()