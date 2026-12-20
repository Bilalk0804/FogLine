const API_BASE = window.FOGLINE_API_BASE || "http://127.0.0.1:8000";
const STORAGE_KEY = "foglineTripId";
const TOKEN_KEY = "foglineJwt";
const EMAIL_KEY = "foglineEmail";

const authPanel = document.getElementById("auth-panel");
const authForm = document.getElementById("auth-form");
const authError = document.getElementById("auth-error");
const authStatus = document.getElementById("auth-status");
const logoutBtn = document.getElementById("logout-btn");
const tabLogin = document.getElementById("tab-login");
const tabRegister = document.getElementById("tab-register");
const authSubmit = document.getElementById("auth-submit");

const form = document.getElementById("trip-form");
const formPanel = document.getElementById("form-panel");
const statusPanel = document.getElementById("status-panel");
const dateInput = form.elements.namedItem("journey_date");
if (dateInput && !dateInput.value) {
  dateInput.value = new Date().toISOString().slice(0, 10);
}

let pollTimer = null;
let authMode = "login";

function getToken() {
  return sessionStorage.getItem(TOKEN_KEY);
}

function authHeaders(extra = {}) {
  const token = getToken();
  const headers = { ...extra };
  if (token) headers.Authorization = `Bearer ${token}`;
  return headers;
}

function setSession(token, email) {
  sessionStorage.setItem(TOKEN_KEY, token);
  if (email) sessionStorage.setItem(EMAIL_KEY, email);
}

function clearSession() {
  sessionStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(EMAIL_KEY);
}

function showLoggedOut() {
  authPanel.classList.remove("hidden");
  formPanel.classList.add("hidden");
  statusPanel.classList.add("hidden");
  authStatus.classList.add("hidden");
  logoutBtn.classList.add("hidden");
  if (pollTimer) clearInterval(pollTimer);
}

function showLoggedIn() {
  const email = sessionStorage.getItem(EMAIL_KEY) || "signed in";
  authPanel.classList.add("hidden");
  authStatus.textContent = `Signed in as ${email}`;
  authStatus.classList.remove("hidden");
  logoutBtn.classList.remove("hidden");
  const existing = localStorage.getItem(STORAGE_KEY);
  if (existing) {
    showStatus();
    refreshTrip(existing).catch((err) => {
      console.error(err);
      if (String(err.message).includes("401")) {
        clearSession();
        showLoggedOut();
      }
    });
    startPolling(existing);
  } else {
    formPanel.classList.remove("hidden");
    statusPanel.classList.add("hidden");
  }
}

function showStatus() {
  formPanel.classList.add("hidden");
  statusPanel.classList.remove("hidden");
}

function setAuthMode(mode) {
  authMode = mode;
  authSubmit.textContent = mode === "login" ? "Login" : "Register";
  tabLogin.classList.toggle("active", mode === "login");
  tabRegister.classList.toggle("active", mode === "register");
  authError.textContent = "";
}

function fmtVis(m) {
  if (m == null) return "n/a";
  if (m < 200) return `${Math.round(m)} m (dense fog)`;
  if (m < 1000) return `${Math.round(m)} m (poor)`;
  return `${Math.round(m)} m`;
}

async function refreshTrip(tripId) {
  const res = await fetch(`${API_BASE}/trips/${tripId}`, {
    headers: authHeaders(),
  });
  if (res.status === 401) {
    clearSession();
    showLoggedOut();
    throw new Error("401 unauthorized");
  }
  if (!res.ok) throw new Error(`GET /trips failed (${res.status})`);
  const data = await res.json();
  const trip = data.trip;
  const snap = data.latest_status;

  document.getElementById("trip-meta").textContent =
    `${trip.train_number} · ${trip.boarding_station} → ${trip.destination_station} · ${trip.journey_date} · id ${trip.trip_id}`;

  const delay =
    trip.last_estimated_delay_min ??
    snap?.estimated_delay_min ??
    snap?.train_delay_min;
  document.getElementById("delay").textContent =
    delay == null ? "Waiting for first poll…" : `${delay} min`;

  document.getElementById("leave-by").textContent =
    trip.leave_for_station_at || "—";

  document.getElementById("confidence").textContent =
    trip.agent_confidence == null
      ? "—"
      : `${Math.round(trip.agent_confidence * 100)}%`;

  const list = document.getElementById("visibility-list");
  list.innerHTML = "";
  const rows = snap?.visibility_by_station || [];
  if (!rows.length) {
    list.innerHTML = "<li>No visibility snapshot yet — run a poll.</li>";
  } else {
    for (const row of rows) {
      const li = document.createElement("li");
      li.textContent = `${row.station_code}${row.name ? ` (${row.name})` : ""}: ${fmtVis(row.visibility_m)}`;
      list.appendChild(li);
    }
  }

  document.getElementById("family-msg").textContent =
    trip.last_message_to_family || "No family alert sent yet.";
  document.getElementById("traveller-msg").textContent =
    trip.last_message_to_traveller || "—";
  document.getElementById("sns-note").textContent = trip.sns_subscribe_note || "";
}

function startPolling(tripId) {
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = setInterval(() => {
    refreshTrip(tripId).catch(console.error);
  }, 30000);
}

tabLogin.addEventListener("click", () => setAuthMode("login"));
tabRegister.addEventListener("click", () => setAuthMode("register"));

authForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  authError.textContent = "";
  const data = new FormData(authForm);
  const body = {
    email: data.get("email"),
    password: data.get("password"),
  };
  const path = authMode === "login" ? "/auth/login" : "/auth/register";
  try {
    const res = await fetch(`${API_BASE}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const json = await res.json().catch(() => ({}));
    if (!res.ok) {
      authError.textContent =
        typeof json.detail === "string"
          ? json.detail
          : `Auth failed (${res.status})`;
      return;
    }
    setSession(json.access_token, json.email || body.email);
    showLoggedIn();
  } catch (err) {
    authError.textContent = `Network error: ${err.message}`;
  }
});

logoutBtn.addEventListener("click", () => {
  clearSession();
  localStorage.removeItem(STORAGE_KEY);
  showLoggedOut();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!getToken()) {
    showLoggedOut();
    return;
  }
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
  const res = await fetch(`${API_BASE}/trips`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(body),
  });
  if (res.status === 401) {
    clearSession();
    showLoggedOut();
    return;
  }
  const json = await res.json();
  if (!res.ok) {
    alert(typeof json.detail === "string" ? json.detail : "Failed to create trip");
    return;
  }
  localStorage.setItem(STORAGE_KEY, json.trip_id);
  showStatus();
  await refreshTrip(json.trip_id);
  startPolling(json.trip_id);
});

document.getElementById("poll-now").addEventListener("click", async () => {
  const tripId = localStorage.getItem(STORAGE_KEY);
  if (!tripId || !getToken()) return;
  const btn = document.getElementById("poll-now");
  btn.disabled = true;
  btn.textContent = "Polling…";
  try {
    const res = await fetch(`${API_BASE}/poll`, {
      method: "POST",
      headers: authHeaders(),
    });
    if (res.status === 401) {
      clearSession();
      showLoggedOut();
      return;
    }
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      alert(typeof body.detail === "string" ? body.detail : `Poll failed (${res.status})`);
      return;
    }
    await refreshTrip(tripId);
  } catch (err) {
    console.warn(err);
    alert(`Poll failed: ${err.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = "Run poll now";
  }
});

if (getToken()) {
  showLoggedIn();
} else {
  showLoggedOut();
}
