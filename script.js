const API_BASE = "/api";
let knownPatientNotificationIds = null;

async function apiFetch(endpoint, options = {}) {
    const headers = { Accept: "application/json", ...(options.headers || {}) };
    if (options.body && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
    const response = await fetch(`${API_BASE}${endpoint}`, {
        credentials: "same-origin",
        ...options,
        headers
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
        throw new Error(data.message || `Request failed (${response.status})`);
    }
    return data;
}

function escapeHtml(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, character => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    })[character]);
}

function localDateString(date = new Date()) {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, "0");
    const day = String(date.getDate()).padStart(2, "0");
    return `${year}-${month}-${day}`;
}

function showMessage(message) {
    window.alert(message);
}

async function validateRegister() {
    const form = document.querySelector("form");
    const payload = {
        name: document.getElementById("name").value.trim(),
        age: document.getElementById("age").value || null,
        gender: document.getElementById("gender").value,
        phone: document.getElementById("phone").value.trim(),
        email: document.getElementById("email").value.trim(),
        address: document.getElementById("address").value.trim(),
        password: document.getElementById("password").value,
        confirmPassword: document.getElementById("confirmPassword").value
    };
    if (!form.reportValidity()) return false;
    try {
        const result = await apiFetch("/register", { method: "POST", body: JSON.stringify(payload) });
        showMessage(result.message);
        window.location.href = "/login";
    } catch (error) {
        showMessage(error.message);
    }
    return false;
}

async function validateLogin() {
    const payload = {
        email: document.getElementById("email").value.trim(),
        password: document.getElementById("loginPassword").value
    };
    try {
        const result = await apiFetch("/login", { method: "POST", body: JSON.stringify(payload) });
        window.location.href = "/patient";
    } catch (error) {
        showMessage(error.message);
    }
    return false;
}

async function adminLogin(event) {
    event.preventDefault();
    const payload = {
        username: document.getElementById("adminUsername").value.trim(),
        password: document.getElementById("adminPassword").value
    };
    try {
        await apiFetch("/admin/login", { method: "POST", body: JSON.stringify(payload) });
        window.location.href = "/admin";
    } catch (error) {
        showMessage(error.message);
    }
}

async function logout() {
    try {
        await apiFetch("/logout", { method: "POST" });
    } catch (error) {
        console.error("Logout failed:", error);
    }
    window.location.href = "/";
}

async function loadPatientProfile() {
    const { profile } = await apiFetch("/profile");
    document.getElementById("profileName").value = profile.name || "";
    document.getElementById("profileEmail").value = profile.email || "";
    document.getElementById("profileAge").value = profile.age || "";
    document.getElementById("profileGender").value = profile.gender || "";
    document.getElementById("profilePhone").value = profile.phone || "";
    document.getElementById("profileAddress").value = profile.address || "";
}

async function savePatientProfile(event) {
    event.preventDefault();
    const payload = {
        name: document.getElementById("profileName").value.trim(),
        age: document.getElementById("profileAge").value || null,
        gender: document.getElementById("profileGender").value,
        phone: document.getElementById("profilePhone").value.trim(),
        address: document.getElementById("profileAddress").value.trim()
    };
    try {
        const result = await apiFetch("/profile", { method: "PUT", body: JSON.stringify(payload) });
        showMessage(result.message);
    } catch (error) {
        showMessage(error.message);
    }
}

function doctorAvailabilityText(doctor) {
    if (!doctor.is_active) return "Inactive";
    if (!doctor.is_available || !doctor.available_days || !doctor.start_time || !doctor.end_time) return "Unavailable";
    return `Available · ${doctor.available_days} · ${doctor.start_time}–${doctor.end_time}`;
}

async function loadPatientDoctors() {
    const { doctors } = await apiFetch("/doctors");
    const select = document.getElementById("doctorSelect");
    select.innerHTML = '<option value="">Choose an available doctor</option>';
    doctors.forEach(doctor => {
        const option = document.createElement("option");
        option.value = doctor.id;
        option.textContent = `${doctor.name} (${doctor.specialization || "Unspecified"})`;
        option.disabled = !doctor.is_available || !doctor.available_days || !doctor.start_time || !doctor.end_time;
        select.appendChild(option);
    });

    const directory = document.getElementById("doctorDirectory");
    if (!doctors.length) {
        directory.innerHTML = '<p class="empty-state">No doctors are currently listed.</p>';
        return;
    }
    directory.innerHTML = doctors.map(doctor => `
        <article class="directory-card">
            <h3>${escapeHtml(doctor.name)}</h3>
            <p><strong>Specialization:</strong> ${escapeHtml(doctor.specialization || "Not specified")}</p>
            <p><strong>Phone:</strong> ${escapeHtml(doctor.phone || "Not provided")}</p>
            <p><strong>Email:</strong> ${escapeHtml(doctor.email || "Not provided")}</p>
            <p><strong>Schedule:</strong> ${escapeHtml(doctor.available_days || "Not configured")}
                ${doctor.start_time && doctor.end_time ? `${escapeHtml(doctor.start_time)}–${escapeHtml(doctor.end_time)}` : ""}</p>
            <span class="availability ${doctor.is_available && doctor.available_days && doctor.start_time ? "available" : "unavailable"}">
                ${escapeHtml(doctorAvailabilityText(doctor))}
            </span>
        </article>`).join("");
}

async function loadSlotOptions(dateInput) {
    const row = dateInput.closest(".preferred-slot");
    const select = row.querySelector(".slot-time");
    const doctorId = document.getElementById("doctorSelect").value;
    const slotDate = dateInput.value;
    select.innerHTML = '<option value="">Loading times...</option>';
    select.disabled = true;
    if (!doctorId || !slotDate) {
        select.innerHTML = '<option value="">Choose doctor and date first</option>';
        select.disabled = false;
        return;
    }
    try {
        const { slots } = await apiFetch(`/doctors/${doctorId}/availability?date=${encodeURIComponent(slotDate)}`);
        select.innerHTML = '<option value="">Choose an available time</option>';
        if (!slots.length) {
            select.innerHTML = '<option value="">No available times on this date</option>';
        } else {
            slots.forEach(slot => {
                const option = document.createElement("option");
                option.value = slot;
                option.textContent = slot;
                select.appendChild(option);
            });
        }
    } catch (error) {
        select.innerHTML = '<option value="">Unable to load times</option>';
        showMessage(error.message);
    } finally {
        select.disabled = false;
    }
}

async function submitAppointmentRequest(event) {
    event.preventDefault();
    const doctorId = Number(document.getElementById("doctorSelect").value);
    const slots = [];
    for (const row of document.querySelectorAll(".preferred-slot")) {
        const dateInput = row.querySelector(".slot-date");
        const timeSelect = row.querySelector(".slot-time");
        if (!dateInput.value && !timeSelect.value) continue;
        if (!dateInput.value || !timeSelect.value) {
            showMessage("Choose both a date and available time for each preferred slot.");
            return;
        }
        slots.push({ date: dateInput.value, time: timeSelect.value });
    }
    if (slots.length < 2 || slots.length > 3) {
        showMessage("Submit two or three preferred slots.");
        return;
    }
    try {
        const result = await apiFetch("/appointments", {
            method: "POST",
            body: JSON.stringify({
                doctor_id: doctorId,
                slots,
                reason: document.getElementById("appointmentReason").value.trim()
            })
        });
        showMessage(result.message);
        document.getElementById("appointmentRequestForm").reset();
        document.querySelectorAll(".slot-time").forEach(select => {
            select.innerHTML = '<option value="">Choose date first</option>';
        });
        await loadPatientAppointments();
    } catch (error) {
        showMessage(error.message);
    }
}

function statusBadge(status) {
    const safeStatus = String(status || "pending").toLowerCase();
    return `<span class="status-badge status-${escapeHtml(safeStatus)}">${escapeHtml(safeStatus)}</span>`;
}

async function loadPatientAppointments() {
    const target = document.getElementById("patientAppointments");
    const { appointments } = await apiFetch("/appointments/mine");
    const notifications = appointments.flatMap(appointment => appointment.notifications || []);
    const notificationIds = new Set(notifications.map(notification => notification.id));
    if (knownPatientNotificationIds === null) {
        knownPatientNotificationIds = notificationIds;
    } else {
        notifications.forEach(notification => {
            if (!knownPatientNotificationIds.has(notification.id)) {
                showBrowserNotification(notification);
            }
        });
        knownPatientNotificationIds = notificationIds;
    }
    if (!appointments.length) {
        target.innerHTML = '<p class="empty-state">You have no appointment requests or appointments yet.</p>';
        return;
    }
    target.innerHTML = appointments.map(appointment => {
        const preferences = (appointment.preferences || []).map(preference =>
            `<li>${escapeHtml(preference.slot_date)} at ${escapeHtml(preference.slot_time)}</li>`).join("");
        const alternatives = (appointment.alternatives || [])
            .filter(alternative => alternative.status === "proposed")
            .map(alternative => `
                <li>${escapeHtml(alternative.proposed_date)} at ${escapeHtml(alternative.proposed_time)}
                    <button class="btn btn-secondary btn-small" onclick="requestAlternative(${appointment.id}, ${alternative.id})">
                        Request this alternative
                    </button>
                </li>`).join("");
        const notices = (appointment.notifications || []).map(notification =>
            `<li>${escapeHtml(notification.message)} <small>${escapeHtml(notification.created_at)}</small></li>`).join("");
        const selected = appointment.status === "confirmed" && appointment.appointment_date
            ? `<p><strong>Approved appointment:</strong> ${escapeHtml(appointment.appointment_date)} at ${escapeHtml(appointment.appointment_time)}</p>`
            : "";
        const cancel = ["pending", "confirmed"].includes(appointment.status)
            ? `<button class="btn btn-danger btn-small" onclick="cancelPatientAppointment(${appointment.id})">Cancel</button>`
            : "";
        return `<article class="appointment-card">
            <div class="appointment-card-header">
                <h3>${escapeHtml(appointment.doctor_name || "Doctor")} · ${escapeHtml(appointment.doctor_specialization || "")}</h3>
                ${statusBadge(appointment.status)}
            </div>
            <p><strong>Request submitted:</strong> ${escapeHtml(appointment.created_at || "")}</p>
            ${selected}
            <p><strong>Preferred slots:</strong></p><ol>${preferences || "<li>No preferences recorded</li>"}</ol>
            ${alternatives ? `<p><strong>Alternative times suggested:</strong></p><ul>${alternatives}</ul>` : ""}
            ${appointment.reason ? `<p><strong>Reason:</strong> ${escapeHtml(appointment.reason)}</p>` : ""}
            <p><strong>Status updates:</strong></p><ul class="notification-list">${notices || "<li>No updates yet</li>"}</ul>
            ${cancel}
        </article>`;
    }).join("");
}

function showBrowserNotification(notification) {
    if (!("Notification" in window) || Notification.permission !== "granted") return;
    const alert = new Notification("MediQue appointment update", {
        body: notification.message,
        tag: `medique-event-${notification.id}`
    });
    alert.onclick = () => window.focus();
}

async function enablePatientNotifications() {
    if (!("Notification" in window)) {
        showMessage("This browser does not support desktop notifications.");
        return;
    }
    const permission = await Notification.requestPermission();
    const button = document.getElementById("enableNotifications");
    if (permission === "granted") {
        button.textContent = "Desktop notifications enabled";
        button.disabled = true;
        showMessage("Desktop notifications are enabled while this dashboard is open.");
    } else {
        showMessage("Notification permission was not granted. Appointment updates will still appear on your dashboard.");
    }
}

async function requestAlternative(appointmentId, alternativeId) {
    try {
        const result = await apiFetch(`/appointments/${appointmentId}/alternatives/${alternativeId}/request`, { method: "POST" });
        showMessage(result.message);
        await loadPatientAppointments();
    } catch (error) {
        showMessage(error.message);
    }
}

async function cancelPatientAppointment(appointmentId) {
    if (!window.confirm("Cancel this appointment request or confirmed appointment?")) return;
    try {
        const result = await apiFetch(`/appointments/${appointmentId}/cancel`, { method: "POST" });
        showMessage(result.message);
        await loadPatientAppointments();
        await refreshDoctorAvailability();
    } catch (error) {
        showMessage(error.message);
    }
}

async function refreshDoctorAvailability() {
    const doctorId = document.getElementById("doctorSelect").value;
    if (!doctorId) return;
    for (const input of document.querySelectorAll(".slot-date")) {
        if (input.value) await loadSlotOptions(input);
    }
}

function setMinimumDates() {
    document.querySelectorAll('input[type="date"]').forEach(input => {
        input.min = localDateString();
    });
}

async function initializePatientDashboard() {
    setMinimumDates();
    document.getElementById("profileForm").addEventListener("submit", savePatientProfile);
    document.getElementById("appointmentRequestForm").addEventListener("submit", submitAppointmentRequest);
    const notificationButton = document.getElementById("enableNotifications");
    notificationButton.addEventListener("click", enablePatientNotifications);
    if ("Notification" in window && Notification.permission === "granted") {
        notificationButton.textContent = "Desktop notifications enabled";
        notificationButton.disabled = true;
    }
    document.getElementById("doctorSelect").addEventListener("change", refreshDoctorAvailability);
    document.querySelectorAll(".slot-date").forEach(input => input.addEventListener("change", () => loadSlotOptions(input)));
    await Promise.all([loadPatientProfile(), loadPatientDoctors(), loadPatientAppointments()]);
}

async function loadAdminDoctors() {
    const { doctors } = await apiFetch("/doctors");
    const body = document.getElementById("doctorTableBody");
    const blockoutSelect = document.getElementById("blockoutDoctor");
    if (!doctors.length) {
        body.innerHTML = '<tr><td colspan="6" class="text-center">No doctors have been added.</td></tr>';
    } else {
        body.innerHTML = doctors.map(doctor => `
            <tr>
                <td>${escapeHtml(doctor.name)}</td>
                <td>${escapeHtml(doctor.specialization || "")}</td>
                <td>${escapeHtml(doctor.phone || "")}<br>${escapeHtml(doctor.email || "")}</td>
                <td>${escapeHtml(doctor.available_days || "Not configured")}<br>
                    ${escapeHtml(doctor.start_time || "")}${doctor.end_time ? `–${escapeHtml(doctor.end_time)}` : ""}</td>
                <td>${escapeHtml(doctorAvailabilityText(doctor))}</td>
                <td class="action-cell">
                    <button class="btn btn-primary btn-small" onclick="editDoctor(${doctor.id})">Edit</button>
                    <button class="btn btn-info btn-small" onclick="toggleDoctorAvailability(${doctor.id}, ${!doctor.is_available})">
                        Set ${doctor.is_available ? "Unavailable" : "Available"}
                    </button>
                    ${doctor.is_active ? `<button class="btn btn-danger btn-small" onclick="deactivateDoctor(${doctor.id})">Remove</button>` : ""}
                </td>
            </tr>`).join("");
    }
    const activeDoctors = doctors.filter(doctor => doctor.is_active);
    blockoutSelect.innerHTML = '<option value="">Select a doctor</option>' +
        activeDoctors.map(doctor => `<option value="${doctor.id}">${escapeHtml(doctor.name)}</option>`).join("");
    await loadBlockouts();
}

async function saveDoctor(event) {
    event.preventDefault();
    const id = document.getElementById("doctorId").value;
    const payload = {
        name: document.getElementById("doctorName").value.trim(),
        specialization: document.getElementById("doctorSpecialization").value.trim(),
        phone: document.getElementById("doctorPhone").value.trim(),
        email: document.getElementById("doctorEmail").value.trim(),
        available_days: Array.from(document.querySelectorAll('input[name="doctorDay"]:checked')).map(item => item.value),
        start_time: document.getElementById("workingStart").value,
        end_time: document.getElementById("workingEnd").value,
        is_available: document.getElementById("doctorAvailable").checked
    };
    try {
        const result = await apiFetch(id ? `/doctors/${id}` : "/doctors", {
            method: id ? "PUT" : "POST",
            body: JSON.stringify(payload)
        });
        showMessage(result.message);
        resetDoctorForm();
        await loadAdminDoctors();
        await loadAdminAppointments();
    } catch (error) {
        showMessage(error.message);
    }
}

function resetDoctorForm() {
    document.getElementById("doctorForm").reset();
    document.getElementById("doctorId").value = "";
    document.getElementById("doctorSaveButton").textContent = "Add Doctor";
    document.getElementById("cancelDoctorEdit").hidden = true;
}

async function editDoctor(doctorId) {
    const { doctors } = await apiFetch("/doctors");
    const doctor = doctors.find(item => item.id === doctorId);
    if (!doctor) return;
    document.getElementById("doctorId").value = doctor.id;
    document.getElementById("doctorName").value = doctor.name || "";
    document.getElementById("doctorSpecialization").value = doctor.specialization || "";
    document.getElementById("doctorPhone").value = doctor.phone || "";
    document.getElementById("doctorEmail").value = doctor.email || "";
    document.getElementById("workingStart").value = doctor.start_time || "";
    document.getElementById("workingEnd").value = doctor.end_time || "";
    document.getElementById("doctorAvailable").checked = Boolean(doctor.is_available);
    document.querySelectorAll('input[name="doctorDay"]').forEach(input => {
        input.checked = (doctor.available_days || "").split(",").includes(input.value);
    });
    document.getElementById("doctorSaveButton").textContent = "Save Doctor";
    document.getElementById("cancelDoctorEdit").hidden = false;
    document.getElementById("doctorForm").scrollIntoView({ behavior: "smooth" });
}

async function toggleDoctorAvailability(doctorId, isAvailable) {
    const { doctors } = await apiFetch("/doctors");
    const doctor = doctors.find(item => item.id === doctorId);
    if (!doctor) return;
    try {
        const result = await apiFetch(`/doctors/${doctorId}`, {
            method: "PUT",
            body: JSON.stringify({
                name: doctor.name,
                specialization: doctor.specialization,
                phone: doctor.phone,
                email: doctor.email,
                available_days: (doctor.available_days || "").split(",").filter(Boolean),
                start_time: doctor.start_time,
                end_time: doctor.end_time,
                is_available: isAvailable
            })
        });
        showMessage(result.message);
        await loadAdminDoctors();
    } catch (error) {
        showMessage(error.message);
    }
}

async function deactivateDoctor(doctorId) {
    if (!window.confirm("Remove this doctor from the active directory? Existing appointment history will be preserved.")) return;
    try {
        const result = await apiFetch(`/doctors/${doctorId}`, { method: "DELETE" });
        showMessage(result.message);
        await loadAdminDoctors();
    } catch (error) {
        showMessage(error.message);
    }
}

async function loadBlockouts() {
    const doctorId = document.getElementById("blockoutDoctor").value;
    const target = document.getElementById("blockoutList");
    if (!doctorId) {
        target.innerHTML = '<p class="text-muted">Select a doctor to view blocked dates and times.</p>';
        return;
    }
    const { blockouts } = await apiFetch(`/doctors/${doctorId}/blockouts`);
    if (!blockouts.length) {
        target.innerHTML = '<p class="empty-state">No blocked dates or times.</p>';
        return;
    }
    target.innerHTML = `<table class="admin-table"><thead><tr><th>Date</th><th>Time</th><th>Reason</th><th></th></tr></thead><tbody>
        ${blockouts.map(item => `<tr><td>${escapeHtml(item.blocked_date)}</td>
        <td>${item.start_time ? `${escapeHtml(item.start_time)}–${escapeHtml(item.end_time)}` : "Full day"}</td>
        <td>${escapeHtml(item.reason || "")}</td><td><button class="btn btn-danger btn-small" onclick="removeBlockout(${item.id})">Remove</button></td></tr>`).join("")}
        </tbody></table>`;
}

async function createBlockout(event) {
    event.preventDefault();
    const doctorId = document.getElementById("blockoutDoctor").value;
    try {
        const result = await apiFetch(`/doctors/${doctorId}/blockouts`, {
            method: "POST",
            body: JSON.stringify({
                date: document.getElementById("blockoutDate").value,
                start_time: document.getElementById("blockoutStart").value || null,
                end_time: document.getElementById("blockoutEnd").value || null,
                reason: document.getElementById("blockoutReason").value.trim()
            })
        });
        showMessage(result.message);
        document.getElementById("blockoutForm").reset();
        await loadBlockouts();
    } catch (error) {
        showMessage(error.message);
    }
}

async function removeBlockout(blockoutId) {
    try {
        const result = await apiFetch(`/doctor-blockouts/${blockoutId}`, { method: "DELETE" });
        showMessage(result.message);
        await loadBlockouts();
    } catch (error) {
        showMessage(error.message);
    }
}

async function loadAdminAppointments() {
    const { appointments } = await apiFetch("/appointments/all");
    const body = document.getElementById("appointmentTableBody");
    if (!appointments.length) {
        body.innerHTML = '<tr><td colspan="5" class="text-center">No appointment requests or appointments.</td></tr>';
    } else {
        body.innerHTML = appointments.map(appointment => {
            const preferences = (appointment.preferences || []).map(preference =>
                `<option value="${preference.id}">${escapeHtml(preference.slot_date)} at ${escapeHtml(preference.slot_time)}</option>`).join("");
            const pendingActions = appointment.status === "pending" ? `
                ${preferences ? `<select id="approval-${appointment.id}" aria-label="Choose preferred slot">${preferences}</select>
                <button class="btn btn-success btn-small" onclick="approveAppointment(${appointment.id})">Approve selected slot</button>` : "<p>No preferred slots recorded.</p>"}
                <button class="btn btn-danger btn-small" onclick="rejectAppointment(${appointment.id})">Reject</button>
                <form class="alternative-form" onsubmit="return suggestAlternative(event, ${appointment.id})">
                    <label>Suggest alternative date/time</label>
                    <input type="date" name="date" min="${localDateString()}" required>
                    <input type="time" name="time" required>
                    <button class="btn btn-secondary btn-small" type="submit">Suggest</button>
                </form>` : "";
            const statusActions = appointment.status === "confirmed" ? `
                <button class="btn btn-info btn-small" onclick="setAppointmentStatus(${appointment.id}, 'completed')">Mark completed</button>
                <button class="btn btn-danger btn-small" onclick="setAppointmentStatus(${appointment.id}, 'cancelled')">Cancel</button>` : "";
            const patient = `<strong>${escapeHtml(appointment.patient_name || "Patient")}</strong><br>
                ${escapeHtml(appointment.patient_email || "")}<br>${escapeHtml(appointment.patient_phone || "")}
                ${appointment.patient_age ? `<br>Age ${escapeHtml(appointment.patient_age)}` : ""}
                ${appointment.patient_gender ? ` · ${escapeHtml(appointment.patient_gender)}` : ""}
                ${appointment.reason ? `<br><small>${escapeHtml(appointment.reason)}</small>` : ""}`;
            const preferenceList = appointment.preferences && appointment.preferences.length
                ? `<ol>${appointment.preferences.map(item => `<li>${escapeHtml(item.slot_date)} at ${escapeHtml(item.slot_time)}</li>`).join("")}</ol>`
                : "No preferences";
            return `<tr>
                <td>${patient}</td>
                <td>${escapeHtml(appointment.doctor_name || "—")}<br>${escapeHtml(appointment.doctor_specialization || "")}</td>
                <td>${preferenceList}${(appointment.alternatives || []).filter(item => item.status === "proposed").map(item =>
                    `<p>Alternative suggested: ${escapeHtml(item.proposed_date)} at ${escapeHtml(item.proposed_time)}</p>`).join("")}</td>
                <td>${appointment.status === "confirmed" && appointment.appointment_date ? `${escapeHtml(appointment.appointment_date)} at ${escapeHtml(appointment.appointment_time)}` : "—"}</td>
                <td>${statusBadge(appointment.status)}<div class="admin-row-actions">${pendingActions}${statusActions}</div></td>
            </tr>`;
        }).join("");
    }
    const count = status => appointments.filter(item => item.status === status).length;
    document.getElementById("pendingAppointments").textContent = count("pending");
    document.getElementById("confirmedAppointments").textContent = count("confirmed");
    document.getElementById("rejectedAppointments").textContent = count("rejected");
    document.getElementById("cancelledAppointments").textContent = count("cancelled");
    document.getElementById("completedAppointments").textContent = count("completed");
}

async function approveAppointment(appointmentId) {
    const preferenceId = Number(document.getElementById(`approval-${appointmentId}`).value);
    if (!preferenceId || !window.confirm("Approve and reserve this preferred slot?")) return;
    try {
        const result = await apiFetch(`/appointments/${appointmentId}/approve`, {
            method: "POST",
            body: JSON.stringify({ preference_id: preferenceId })
        });
        showMessage(result.message);
        await Promise.all([loadAdminAppointments(), loadBlockouts()]);
    } catch (error) {
        showMessage(error.message);
    }
}

async function rejectAppointment(appointmentId) {
    if (!window.confirm("Reject this appointment request? No preferred slot will be reserved.")) return;
    try {
        const result = await apiFetch(`/appointments/${appointmentId}/reject`, { method: "POST", body: JSON.stringify({}) });
        showMessage(result.message);
        await loadAdminAppointments();
    } catch (error) {
        showMessage(error.message);
    }
}

async function suggestAlternative(event, appointmentId) {
    event.preventDefault();
    const form = event.currentTarget;
    try {
        const result = await apiFetch(`/appointments/${appointmentId}/alternatives`, {
            method: "POST",
            body: JSON.stringify({
                date: form.elements.date.value,
                time: form.elements.time.value
            })
        });
        showMessage(result.message);
        form.reset();
        await loadAdminAppointments();
    } catch (error) {
        showMessage(error.message);
    }
    return false;
}

async function setAppointmentStatus(appointmentId, status) {
    if (!window.confirm(`Mark this appointment ${status}?`)) return;
    try {
        const result = await apiFetch(`/appointments/${appointmentId}/status`, {
            method: "PUT",
            body: JSON.stringify({ status })
        });
        showMessage(result.message);
        await loadAdminAppointments();
    } catch (error) {
        showMessage(error.message);
    }
}

async function loadAdminPatients() {
    const { patients } = await apiFetch("/patients");
    const body = document.getElementById("patientTableBody");
    if (!patients.length) {
        body.innerHTML = '<tr><td colspan="5" class="text-center">No registered patients.</td></tr>';
        return;
    }
    body.innerHTML = patients.map(patient => `
        <tr>
            <td>${escapeHtml(patient.name)}</td>
            <td>${escapeHtml(patient.email)}<br>${escapeHtml(patient.phone || "")}</td>
            <td>${escapeHtml(patient.age || "—")} / ${escapeHtml(patient.gender || "—")}</td>
            <td>${escapeHtml(patient.address || "—")}</td>
            <td><button class="btn btn-primary btn-small" onclick="viewPatientHistory(${patient.id})">View history</button></td>
        </tr>`).join("");
    document.getElementById("totalPatients").textContent = patients.length;
}

async function viewPatientHistory(patientId) {
    const target = document.getElementById("patientHistory");
    try {
        const { appointments } = await apiFetch(`/patients/${patientId}/appointments`);
        target.innerHTML = `<h3>Appointment History</h3>${appointments.length ? `<ul>${
            appointments.map(item => `<li>${escapeHtml(item.doctor_name || "Doctor")} — ${statusBadge(item.status)}
            ${item.status === "confirmed" && item.appointment_date ? `${escapeHtml(item.appointment_date)} at ${escapeHtml(item.appointment_time)}` : "No approved time"}
            ${item.preferences && item.preferences.length ? ` · Preferences: ${item.preferences.map(pref => `${escapeHtml(pref.slot_date)} ${escapeHtml(pref.slot_time)}`).join(", ")}` : ""}</li>`).join("")
        }</ul>` : '<p class="empty-state">No appointment history for this patient.</p>'}`;
        target.scrollIntoView({ behavior: "smooth" });
    } catch (error) {
        showMessage(error.message);
    }
}

async function refreshAdminDashboard() {
    try {
        await Promise.all([loadAdminDoctors(), loadAdminAppointments(), loadAdminPatients()]);
    } catch (error) {
        showMessage(error.message);
    }
}

document.addEventListener("DOMContentLoaded", () => {
    const path = window.location.pathname;
    if (path === "/admin-login") {
        document.getElementById("adminLoginForm").addEventListener("submit", adminLogin);
    }
    if (path === "/patient" || path === "/patient.html") {
        initializePatientDashboard().catch(error => showMessage(error.message));
        window.setInterval(() => loadPatientAppointments().catch(error => console.error(error)), 30000);
    }
    if (path === "/admin" || path === "/admin.html") {
        document.getElementById("doctorForm").addEventListener("submit", saveDoctor);
        document.getElementById("cancelDoctorEdit").addEventListener("click", resetDoctorForm);
        document.getElementById("blockoutForm").addEventListener("submit", createBlockout);
        document.getElementById("blockoutDoctor").addEventListener("change", () => loadBlockouts().catch(error => showMessage(error.message)));
        setMinimumDates();
        refreshAdminDashboard();
        window.setInterval(() => refreshAdminDashboard(), 30000);
    }
});

window.validateRegister = validateRegister;
window.validateLogin = validateLogin;
window.logout = logout;
window.approveAppointment = approveAppointment;
window.rejectAppointment = rejectAppointment;
window.suggestAlternative = suggestAlternative;
window.setAppointmentStatus = setAppointmentStatus;
window.requestAlternative = requestAlternative;
window.cancelPatientAppointment = cancelPatientAppointment;
window.editDoctor = editDoctor;
window.toggleDoctorAvailability = toggleDoctorAvailability;
window.deactivateDoctor = deactivateDoctor;
window.removeBlockout = removeBlockout;
window.viewPatientHistory = viewPatientHistory;
