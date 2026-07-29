// ============================================
// API Base URL
// ============================================
const API_BASE = '/api';

async function apiFetch(endpoint, options = {}) {
    const headers = {
        'Accept': 'application/json',
        ...(options.headers || {})
    };
    if (options.body && !headers['Content-Type']) {
        headers['Content-Type'] = 'application/json';
    }
    return fetch(`${API_BASE}${endpoint}`, {
        credentials: 'include',
        ...options,
        headers
    });
}

// ============================================
// REGISTRATION FUNCTION
// ============================================
async function validateRegister() {
    console.log("🔐 Registration started");
    
    const name = document.getElementById("name").value;
    const email = document.getElementById("email").value;
    const phone = document.getElementById("phone").value;
    const password = document.getElementById("password").value;
    const confirmPassword = document.getElementById("confirmPassword").value;
    const age = document.getElementById("age").value;
    const gender = document.getElementById("gender").value;
    const address = document.getElementById("address").value;

    console.log("📝 Registration data:", { name, email, phone, age, gender });

    // Validate required fields
    if (name === "" || email === "" || phone === "" || 
        password === "" || confirmPassword === "") {
        alert("Please fill all the required fields.");
        return false;
    }

    // Validate password match
    if (password !== confirmPassword) {
        alert("Passwords do not match.");
        return false;
    }

    // Validate password length
    if (password.length < 6) {
        alert("Password must be at least 6 characters long.");
        return false;
    }

    // Validate email format
    const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
    if (!emailRegex.test(email)) {
        alert("Please enter a valid email address.");
        return false;
    }

    // Validate phone number (10 digits)
    const phoneRegex = /^\d{10}$/;
    if (!phoneRegex.test(phone)) {
        alert("Please enter a valid 10-digit phone number.");
        return false;
    }

    try {
        console.log("📤 Sending registration request...");
        
        const response = await apiFetch('/register', {
            method: 'POST',
            body: JSON.stringify({
                name: name,
                email: email,
                phone: phone,
                password: password,
                confirmPassword: confirmPassword,
                age: age || null,
                gender: gender || null,
                address: address || ''
            })
        });

        console.log("📥 Response status:", response.status);
        
        const data = await response.json();
        console.log("📥 Response data:", data);
        
        if (data.success) {
            alert("✅ " + data.message);
            console.log("✅ Registration successful, redirecting to login...");
            window.location.href = "/login";
        } else {
            alert("❌ " + data.message);
            console.error("❌ Registration failed:", data.message);
        }
    } catch (error) {
        console.error("❌ Registration error:", error);
        alert("❌ Error connecting to server. Please make sure the server is running.");
    }

    return false;
}

// ============================================
// LOGIN FUNCTION
// ============================================
async function validateLogin() {
    console.log("🔐 Login started");
    
    const email = document.getElementById("email").value;
    const password = document.getElementById("loginPassword").value;

    console.log("📧 Login attempt for:", email);

    if (email === "" || password === "") {
        alert("Please enter your email and password.");
        return false;
    }

    try {
        console.log("📤 Sending login request...");
        
        const response = await apiFetch('/login', {
            method: 'POST',
            body: JSON.stringify({
                email: email,
                password: password
            })
        });

        console.log("📥 Response status:", response.status);
        console.log("📥 Response headers:", response.headers);
        
        // Check if response is OK
        if (!response.ok) {
            const errorData = await response.json();
            console.error("❌ Server returned error:", errorData);
            alert("❌ " + (errorData.message || "Login failed. Please check your credentials."));
            return false;
        }
        
        const data = await response.json();
        console.log("📥 Response data:", data);
        
        if (data.success) {
            alert("✅ " + data.message);
            console.log("✅ Login successful!");
            
            // Store user info in session storage
            sessionStorage.setItem('user', JSON.stringify(data.user));
            sessionStorage.setItem('logged_in', 'true');
            
            console.log("👤 User data stored:", data.user);
            console.log("🔄 Redirecting to appointment page...");
            
            // Redirect to appointment page
            window.location.href = "/appointment";
        } else {
            alert("❌ " + (data.message || "Login failed"));
            console.error("❌ Login failed:", data.message);
        }
    } catch (error) {
        console.error("❌ Login error:", error);
        alert("❌ Error connecting to server. Please make sure the server is running.");
    }

    return false;
}

// ============================================
// PATIENT DETAILS FUNCTION
// ============================================
function savePatientDetails() {
    console.log("📝 Saving patient details");
    
    const name = document.getElementById("name").value;
    const age = document.getElementById("age").value;
    const gender = document.getElementById("gender").value;
    const phone = document.getElementById("phone").value;
    const email = document.getElementById("email").value;
    const address = document.getElementById("address").value;

    // Validate required fields
    if (!name || !age || !gender || !phone || !email) {
        alert("Please fill all required fields.");
        return false;
    }

    // Validate phone number
    const phoneRegex = /^\d{10}$/;
    if (!phoneRegex.test(phone)) {
        alert("Please enter a valid 10-digit phone number.");
        return false;
    }

    // Validate email
    const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
    if (!emailRegex.test(email)) {
        alert("Please enter a valid email address.");
        return false;
    }

    // Save to session storage
    const patientData = {
        name: name,
        age: age,
        gender: gender,
        phone: phone,
        email: email,
        address: address || ''
    };

    sessionStorage.setItem('patientDetails', JSON.stringify(patientData));
    alert("✅ Patient details saved successfully!");
    console.log("✅ Patient details saved:", patientData);
    
    // Redirect to appointment page
    window.location.href = "/appointment";
    return false;
}

// ============================================
// LOAD DOCTORS FUNCTION
// ============================================
async function loadDoctors() {
    console.log("👨‍⚕️ Loading doctors...");
    
    try {
        const response = await apiFetch('/doctors', {
            method: 'GET'
        });
        
        console.log("📥 Doctors response status:", response.status);
        
        const data = await response.json();
        console.log("📥 Doctors data:", data);
        
        if (data.success && data.doctors.length > 0) {
            const doctorSelect = document.getElementById('doctor');
            doctorSelect.innerHTML = '<option value="">Choose Doctor</option>';
            
            data.doctors.forEach(doctor => {
                const option = document.createElement('option');
                option.value = doctor.name;
                option.textContent = doctor.name + ' (' + (doctor.specialization || 'General') + ')';
                doctorSelect.appendChild(option);
            });
            
            console.log(`✅ Loaded ${data.doctors.length} doctors`);
        } else {
            console.warn("⚠️ No doctors found, using fallback");
            // Use fallback doctors if API fails
            const doctorSelect = document.getElementById('doctor');
            if (doctorSelect) {
                const fallbackDoctors = ['Dr. Smith', 'Dr. Kumar', 'Dr. Priya'];
                doctorSelect.innerHTML = '<option value="">Choose Doctor</option>';
                fallbackDoctors.forEach(doc => {
                    const option = document.createElement('option');
                    option.value = doc;
                    option.textContent = doc;
                    doctorSelect.appendChild(option);
                });
            }
        }
    } catch (error) {
        console.error("❌ Error loading doctors:", error);
        // Use fallback doctors
        const doctorSelect = document.getElementById('doctor');
        if (doctorSelect) {
            const fallbackDoctors = ['Dr. Smith', 'Dr. Kumar', 'Dr. Priya'];
            doctorSelect.innerHTML = '<option value="">Choose Doctor</option>';
            fallbackDoctors.forEach(doc => {
                const option = document.createElement('option');
                option.value = doc;
                option.textContent = doc;
                doctorSelect.appendChild(option);
            });
        }
    }
}

// ============================================
// APPOINTMENT FUNCTION
// ============================================
async function validateAppointment() {
    console.log("📅 Booking appointment...");
    
    const patient = document.getElementById("patient").value;
    const doctor = document.getElementById("doctor").value;
    const date = document.getElementById("date").value;
    const time = document.getElementById("time").value;
    const age = document.getElementById("age").value;
    const gender = document.getElementById("gender").value;
    const reason = document.getElementById("reason").value;

    console.log("📝 Appointment data:", { patient, doctor, date, time, age, gender });

    if (patient === "" || doctor === "" || date === "" || time === "") {
        alert("Please fill all appointment details.");
        return false;
    }

    // Validate date (should be today or future)
    const today = new Date().toISOString().split('T')[0];
    if (date < today) {
        alert("Please select today or a future date for appointment.");
        return false;
    }

    try {
        const user = getCurrentUser();
        const response = await apiFetch('/appointments', {
            method: 'POST',
            body: JSON.stringify({
                patient: patient,
                doctor: doctor,
                date: date,
                time: time,
                age: age || null,
                gender: gender || null,
                reason: reason || '',
                patient_id: user ? user.id : null
            })
        });

        console.log("📥 Appointment response status:", response.status);
        
        const data = await response.json();
        console.log("📥 Appointment response:", data);
        
        if (data.success) {
            alert("✅ " + data.message);
            console.log("✅ Appointment booked!");
            // Clear patient details after booking
            sessionStorage.removeItem('patientDetails');
            window.location.href = "/";
        } else {
            alert("❌ " + data.message);
            console.error("❌ Booking failed:", data.message);
        }
    } catch (error) {
        console.error("❌ Appointment error:", error);
        alert("❌ Error connecting to server. Please try again.");
    }

    return false;
}

// ============================================
// ADMIN FUNCTIONS
// ============================================

// View all patients
async function viewPatients() {
    console.log("👤 Viewing all patients...");
    
    try {
        const response = await apiFetch('/patients', {
            method: 'GET'
        });
        
        const data = await response.json();
        console.log("📥 Patients data:", data);
        
        if (data.success && data.patients.length > 0) {
            let message = "=== 👤 PATIENTS LIST ===\n\n";
            data.patients.forEach((patient, index) => {
                message += `${index + 1}. ${patient.name}\n`;
                message += `   Age: ${patient.age || 'N/A'}\n`;
                message += `   Gender: ${patient.gender || 'N/A'}\n`;
                message += `   Phone: ${patient.phone}\n`;
                message += `   Email: ${patient.email}\n`;
                message += `   Address: ${patient.address || 'N/A'}\n\n`;
            });
            alert(message);
        } else {
            alert("No patients found.");
        }
    } catch (error) {
        console.error("❌ Error fetching patients:", error);
        alert("❌ Error fetching patients.");
    }
}

// View all appointments
async function viewAllAppointments() {
    console.log("📋 Viewing all appointments...");
    
    try {
        const response = await apiFetch('/appointments/all', {
            method: 'GET'
        });
        
        const data = await response.json();
        console.log("📥 Appointments data:", data);
        
        if (data.success && data.appointments.length > 0) {
            let message = "=== 📋 ALL APPOINTMENTS ===\n\n";
            data.appointments.forEach((app, index) => {
                message += `${index + 1}. ID: ${app.id}\n`;
                message += `   Patient: ${app.patient_name}\n`;
                message += `   Doctor: ${app.doctor_name}\n`;
                message += `   Date: ${app.appointment_date}\n`;
                message += `   Time: ${app.appointment_time}\n`;
                message += `   Status: ${app.status.toUpperCase()}\n`;
                message += `   Reason: ${app.reason || 'N/A'}\n\n`;
            });
            alert(message);
        } else {
            alert("No appointments found.");
        }
    } catch (error) {
        console.error("❌ Error fetching appointments:", error);
        alert("❌ Error fetching appointments.");
    }
}

// Add a new doctor
async function addDoctor() {
    console.log("👨‍⚕️ Adding new doctor...");
    
    const name = prompt("Enter doctor's full name:");
    if (!name) return;
    
    const specialization = prompt("Enter specialization (e.g., Cardiologist):");
    if (!specialization) return;
    
    const phone = prompt("Enter phone number:");
    if (!phone) return;
    
    const email = prompt("Enter email address:");
    if (!email) return;
    
    const days = prompt("Enter available days (e.g., Mon-Fri):");
    
    try {
        const response = await apiFetch('/doctors', {
            method: 'POST',
            body: JSON.stringify({
                name: name,
                specialization: specialization,
                phone: phone,
                email: email,
                available_days: days || 'Mon-Fri'
            })
        });
        
        const data = await response.json();
        console.log("📥 Add doctor response:", data);
        
        if (data.success) {
            alert("✅ Doctor added successfully!");
            refreshDashboard();
        } else {
            alert("❌ " + (data.message || "Error adding doctor."));
        }
    } catch (error) {
        console.error("❌ Error adding doctor:", error);
        alert("❌ Error connecting to server.");
    }
}

// Reject (delete) an appointment
async function rejectAppointment() {
    console.log("🗑️ Rejecting appointment...");
    
    const appointmentId = prompt("Enter Appointment ID to reject:");
    if (!appointmentId) return;
    
    if (confirm(`Are you sure you want to reject appointment #${appointmentId}?`)) {
        try {
            const response = await apiFetch(`/appointments/${appointmentId}`, {
                method: 'DELETE'
            });
            
            const data = await response.json();
            console.log("📥 Reject response:", data);
            
            if (data.success) {
                alert("✅ Appointment rejected successfully!");
                refreshDashboard();
            } else {
                alert("❌ " + (data.message || "Error rejecting appointment."));
            }
        } catch (error) {
            console.error("❌ Error rejecting appointment:", error);
            alert("❌ Error connecting to server.");
        }
    }
}

// Update appointment status
async function updateStatus(appointmentId, status) {
    console.log(`🔄 Updating appointment ${appointmentId} to ${status}`);
    
    try {
        const response = await apiFetch(`/appointments/${appointmentId}/status`, {
            method: 'PUT',
            body: JSON.stringify({ status: status })
        });
        
        const data = await response.json();
        console.log("📥 Update status response:", data);
        
        if (data.success) {
            alert(`✅ Appointment ${status}!`);
            refreshDashboard();
        } else {
            alert("❌ " + (data.message || "Error updating status."));
        }
    } catch (error) {
        console.error("❌ Error updating status:", error);
        alert("❌ Error connecting to server.");
    }
}

// Delete appointment
async function deleteAppointment(appointmentId) {
    console.log(`🗑️ Deleting appointment ${appointmentId}`);
    
    if (confirm(`Are you sure you want to delete appointment #${appointmentId}?`)) {
        try {
            const response = await apiFetch(`/appointments/${appointmentId}`, {
                method: 'DELETE'
            });
            
            const data = await response.json();
            console.log("📥 Delete response:", data);
            
            if (data.success) {
                alert("✅ Appointment deleted successfully!");
                refreshDashboard();
            } else {
                alert("❌ " + (data.message || "Error deleting appointment."));
            }
        } catch (error) {
            console.error("❌ Error deleting appointment:", error);
            alert("❌ Error connecting to server.");
        }
    }
}

// Refresh dashboard data
async function refreshDashboard() {
    console.log("🔄 Refreshing dashboard...");
    
    const tbody = document.getElementById('appointmentTableBody');
    if (!tbody) return;
    
    try {
        // Fetch appointments
        const response = await apiFetch('/appointments/all', {
            method: 'GET'
        });
        
        const data = await response.json();
        console.log("📥 Dashboard data:", data);
        
        if (data.success && data.appointments.length > 0) {
            // Update stats
            const total = data.appointments.length;
            const pending = data.appointments.filter(a => a.status === 'pending').length;
            const confirmed = data.appointments.filter(a => a.status === 'confirmed').length;
            
            const totalEl = document.getElementById('totalAppointments');
            const pendingEl = document.getElementById('pendingAppointments');
            const confirmedEl = document.getElementById('confirmedAppointments');
            
            if (totalEl) totalEl.textContent = total;
            if (pendingEl) pendingEl.textContent = pending;
            if (confirmedEl) confirmedEl.textContent = confirmed;
            
            // Update table
            tbody.innerHTML = '';
            data.appointments.forEach(app => {
                const row = document.createElement('tr');
                row.innerHTML = `
                    <td>${app.id}</td>
                    <td>${app.patient_name}</td>
                    <td>${app.doctor_name}</td>
                    <td>${app.appointment_date}</td>
                    <td>${app.appointment_time}</td>
                    <td><span class="status-badge status-${app.status}">${app.status}</span></td>
                    <td>
                        <button onclick="updateStatus(${app.id}, 'confirmed')" class="btn btn-success btn-sm">Confirm</button>
                        <button onclick="updateStatus(${app.id}, 'cancelled')" class="btn btn-danger btn-sm">Cancel</button>
                        <button onclick="deleteAppointment(${app.id})" class="btn btn-danger btn-sm">Delete</button>
                    </td>
                `;
                tbody.appendChild(row);
            });
            
            console.log(`✅ Dashboard updated with ${data.appointments.length} appointments`);
        } else {
            tbody.innerHTML = '<tr><td colspan="7" class="text-center">No appointments found</td></tr>';
            document.getElementById('totalAppointments').textContent = '0';
            document.getElementById('pendingAppointments').textContent = '0';
            document.getElementById('confirmedAppointments').textContent = '0';
        }
        
        // Fetch patient count
        try {
            const patientResponse = await apiFetch('/patients', {
                method: 'GET'
            });
            const patientData = await patientResponse.json();
            if (patientData.success) {
                document.getElementById('totalPatients').textContent = patientData.patients.length;
                console.log(`👤 Total patients: ${patientData.patients.length}`);
            }
        } catch (e) {
            console.error("Error fetching patients:", e);
        }
        
    } catch (error) {
        console.error("❌ Error refreshing dashboard:", error);
        tbody.innerHTML = '<tr><td colspan="7" class="text-center">❌ Error loading data</td></tr>';
    }
}

// ============================================
// LOGOUT FUNCTION
// ============================================
async function logout() {
    console.log("👋 Logging out...");
    try {
        await apiFetch('/logout', { method: 'POST' });
    } catch (error) {
        console.error("Logout API error:", error);
    }
    sessionStorage.removeItem('user');
    sessionStorage.removeItem('patientDetails');
    sessionStorage.removeItem('logged_in');
    alert("✅ Logged out successfully!");
    console.log("✅ Session cleared");
    window.location.href = "/";
}

// ============================================
// PAGE LOAD EVENT HANDLERS
// ============================================
document.addEventListener('DOMContentLoaded', function() {
    console.log("📄 Page loaded:", window.location.pathname);
    
    const currentPath = window.location.pathname;
    
    // ========== ADMIN PAGE ==========
    if (currentPath.includes('admin') || currentPath.includes('admin.html')) {
        console.log("📋 Admin page detected");
        refreshDashboard();
        // Auto-refresh every 30 seconds
        setInterval(refreshDashboard, 30000);
    }
    
    // ========== APPOINTMENT PAGE ==========
    if (currentPath.includes('appointment') || currentPath.includes('appointment.html')) {
        console.log("📅 Appointment page detected");
        loadDoctors();

        const dateInput = document.getElementById('date');
        if (dateInput) {
            dateInput.min = new Date().toISOString().split('T')[0];
        }
        
        // Check if user is logged in
        const loggedIn = sessionStorage.getItem('logged_in');
        const user = sessionStorage.getItem('user');
        
        console.log("🔍 Login status:", { loggedIn, userExists: !!user });
        
        if (user) {
            try {
                const userData = JSON.parse(user);
                console.log("👤 User data loaded:", userData);
                
                // Auto-fill patient name if available
                const patientInput = document.getElementById('patient');
                if (patientInput && userData.name) {
                    patientInput.value = userData.name;
                    console.log("✅ Auto-filled patient name:", userData.name);
                }
            } catch (e) {
                console.error("Error parsing user data:", e);
            }
        } else {
            console.warn("⚠️ No user logged in");
        }
        
        // Load patient details from session storage
        const patientDetails = sessionStorage.getItem('patientDetails');
        if (patientDetails) {
            try {
                const data = JSON.parse(patientDetails);
                console.log("📋 Patient details loaded:", data);
                
                if (data.name) document.getElementById('patient').value = data.name;
                if (data.age) document.getElementById('age').value = data.age;
                if (data.gender) document.getElementById('gender').value = data.gender;
            } catch (e) {
                console.error("Error loading patient details:", e);
            }
        }
    }
    
    // ========== PATIENT DETAILS PAGE ==========
    if (currentPath.includes('patient') || currentPath.includes('patient.html')) {
        console.log("👤 Patient details page detected");
        
        // Check if user is logged in
        const user = sessionStorage.getItem('user');
        if (user) {
            try {
                const userData = JSON.parse(user);
                console.log("👤 User data loaded:", userData);
                
                if (userData.name) document.getElementById('name').value = userData.name;
                if (userData.email) document.getElementById('email').value = userData.email;
            } catch (e) {
                console.error("Error parsing user data:", e);
            }
        }
        
        // Load existing patient details
        const patientDetails = sessionStorage.getItem('patientDetails');
        if (patientDetails) {
            try {
                const data = JSON.parse(patientDetails);
                console.log("📋 Patient details loaded:", data);
                
                if (data.name) document.getElementById('name').value = data.name;
                if (data.age) document.getElementById('age').value = data.age;
                if (data.gender) document.getElementById('gender').value = data.gender;
                if (data.phone) document.getElementById('phone').value = data.phone;
                if (data.email) document.getElementById('email').value = data.email;
                if (data.address) document.getElementById('address').value = data.address;
            } catch (e) {
                console.error("Error loading patient details:", e);
            }
        }
    }
    
    // ========== LOGIN PAGE ==========
    if (currentPath.includes('login') || currentPath.includes('login.html')) {
        console.log("🔐 Login page detected");
        // Check if already logged in
        if (sessionStorage.getItem('logged_in') === 'true') {
            console.log("⚠️ User already logged in, redirecting to appointment");
            window.location.href = "/appointment";
        }
    }
    
    // ========== REGISTER PAGE ==========
    if (currentPath.includes('register') || currentPath.includes('register.html')) {
        console.log("📝 Register page detected");
    }
});

// ============================================
// UTILITY FUNCTIONS
// ============================================

// Check if user is logged in (for protected pages)
function isLoggedIn() {
    const loggedIn = sessionStorage.getItem('logged_in') === 'true';
    console.log("🔍 isLoggedIn:", loggedIn);
    return loggedIn;
}

// Get current user
function getCurrentUser() {
    const user = sessionStorage.getItem('user');
    if (user) {
        try {
            return JSON.parse(user);
        } catch (e) {
            console.error("Error parsing user:", e);
            return null;
        }
    }
    return null;
}

// Redirect to login if not logged in
function requireLogin() {
    if (!isLoggedIn()) {
        console.warn("⚠️ User not logged in, redirecting to login");
        alert("Please login to access this page.");
        window.location.href = "/login";
        return false;
    }
    return true;
}

// ============================================
// CONSOLE LOG FOR DEBUGGING
// ============================================
console.log("✅ Patient Appointment System loaded successfully!");
console.log("📡 API Base URL:", API_BASE);
console.log("👤 User logged in:", isLoggedIn());
console.log("🔍 Current path:", window.location.pathname);

// Export functions for global use
window.validateRegister = validateRegister;
window.validateLogin = validateLogin;
window.savePatientDetails = savePatientDetails;
window.validateAppointment = validateAppointment;
window.loadDoctors = loadDoctors;
window.viewPatients = viewPatients;
window.viewAllAppointments = viewAllAppointments;
window.addDoctor = addDoctor;
window.rejectAppointment = rejectAppointment;
window.updateStatus = updateStatus;
window.deleteAppointment = deleteAppointment;
window.refreshDashboard = refreshDashboard;
window.logout = logout;
window.isLoggedIn = isLoggedIn;
window.getCurrentUser = getCurrentUser;
window.requireLogin = requireLogin;