// Registration Form Validation
function validateRegister() {

    let name = document.getElementById("name").value;
    let email = document.getElementById("email").value;
    let phone = document.getElementById("phone").value;
    let password = document.getElementById("password").value;
    let confirmPassword =
        document.getElementById("confirmPassword").value;

    if (
        name === "" ||
        email === "" ||
        phone === "" ||
        password === "" ||
        confirmPassword === ""
    ) {
        alert("Please fill all the fields.");
        return false;
    }

    if (password !== confirmPassword) {
        alert("Passwords do not match.");
        return false;
    }

    alert("Registration Successful!");

    // Redirect to Login Page
    window.location.href = "login.html";

    return false;
}


// Login Form Validation
function validateLogin() {

    let email = document.getElementById("email").value;
    let password =
        document.getElementById("loginPassword").value;

    if (email === "" || password === "") {
        alert("Please enter your email and password.");
        return false;
    }

    alert("Login Successful!");

    // Redirect to Appointment Page
    window.location.href = "appointment.html";

    return false;
}


// Appointment Form Validation
function validateAppointment() {

    let patient =
        document.getElementById("patient").value;

    let doctor =
        document.getElementById("doctor").value;

    let date =
        document.getElementById("date").value;

    let time =
        document.getElementById("time").value;


    if (
        patient === "" ||
        doctor === "" ||
        date === "" ||
        time === ""
    ) {
        alert("Please fill all appointment details.");
        return false;
    }

    alert("Appointment Booked Successfully!");

    // Redirect to Home Page
    window.location.href = "index.html";

    return false;
}