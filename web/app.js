const API_BASE = window.FOGLINE_API_BASE || "http://127.0.0.1:8000";
const STORAGE_KEY = "foglineTripId";

const form = document.getElementById("trip-form");
const formPanel = document.getElementById("form-panel");
const statusPanel = document.getElementById("status-panel");
const dateInput = form.elements.namedItem("journey_date");
if (dateInput && !dateInput.value) {
  dateInput.value = new Date().toISOString().slice(0, 10);
}

let pollTimer = null;

function showStatus() {
  formPanel.classList.add("hidden");
  statusPanel.classList.remove("hidden");
}

function fmtVis(m) {
  if (m == null) return "n/a";
  if (m < 200) return `${Math.round(m)} m (dense fog)`;
  if (m < 1000) return `${Math.round(m)} m (poor)`;
  return `${Math.round(m)} m`;
}

async function refreshTrip(tripId) {
  const res = await fetch(`${API_BASE}/trips/${tripId}`);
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
  const res = await fetch(`${API_BASE}/trips`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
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
  if (!tripId) return;
  try {
    await fetch(`${API_BASE}/dev/poll`, { method: "POST" });
  } catch (err) {
    console.warn(err);
  }
  await refreshTrip(tripId);
});

const existing = localStorage.getItem(STORAGE_KEY);
if (existing) {
  showStatus();
  refreshTrip(existing).catch(console.error);
  startPolling(existing);
}
