const API_BASE = localStorage.getItem("foglineApiBase") || "http://127.0.0.1:8000";

const form = document.getElementById("trip-form");
const out = document.getElementById("out");
const dateInput = form.elements.namedItem("journey_date");
if (dateInput && !dateInput.value) {
  dateInput.value = new Date().toISOString().slice(0, 10);
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = new FormData(form);
  const body = {
    train_number: data.get("train_number"),
    journey_date: data.get("journey_date"),
    boarding_station: data.get("boarding_station"),
    destination_station: data.get("destination_station"),
    family_contact: {
      name: data.get("family_name"),
      email: data.get("family_email") || null,
      phone: null,
    },
  };
  out.textContent = "Creating trip…";
  try {
    const res = await fetch(`${API_BASE}/trips`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const json = await res.json();
    out.textContent = JSON.stringify(json, null, 2);
  } catch (err) {
    out.textContent = String(err);
  }
});
