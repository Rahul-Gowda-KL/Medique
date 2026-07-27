function validateRegister() {
    let name = document.getElementById("name").value;
    let email = document.getElementById("email").value;
    let phone = document.getElementById("phone").value;
    let password = document.getElementById("password").value;

    if (name === "" || email === "" || phone === "" || password === "") {
        alert("Please fill all fields.");
        return false;
    }

    alert("Registration Successful!");
    return true;
}

// Login Form Validation
function validateLogin() {
    let username = document.getElementById("username").value;
    let password = document.getElementById("loginPassword").value;

    if (username === "" || password === "") {
        alert("Please enter username and password.");
        return false;
    }

    alert("Login Successful!");
    return true;
}

// Appointment Form Validation
function validateAppointment() {
    let patient = document.getElementById("patient").value;
    let doctor = document.getElementById("doctor").value;
    let date = document.getElementById("date").value;
    let time = document.getElementById("time").value;

    if (patient === "" || doctor === "" || date === "" || time === "") {
        alert("Please fill all appointment details.");
        return false;
    }

    alert("Appointment Booked Successfully!");
    return true;
}