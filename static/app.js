let unitMode = 'C'; // 'C' or 'F'
let lastTimestamp = null;
let authState = { loggedIn: false, username: null };

document.addEventListener('DOMContentLoaded', () => {
  bindEvents();
  refreshStatus();
  setInterval(refreshStatus, 3000);
  setInterval(tickLastUpdateTimer, 1000);
});

function bindEvents() {
  document.getElementById('unitToggleBtn').addEventListener('click', () => {
    unitMode = unitMode === 'C' ? 'F' : 'C';
    document.getElementById('unitLabel').textContent = `°${unitMode}`;
    refreshStatus();
  });

  document.getElementById('navConnectBtn').addEventListener('click', () => sendConnection('connect'));
  document.getElementById('connectBtn').addEventListener('click', () => sendConnection('connect'));
  document.getElementById('disconnectBtn').addEventListener('click', () => sendConnection('disconnect'));

  document.getElementById('regenKeyBtn').addEventListener('click', () => {
    const rand = Math.random().toString(36).substring(2, 10);
    document.getElementById('apiKeyInput').value = `sr-esp32-${rand}`;
    updateEndpointPreview();
  });

  ['connMode', 'deviceIdInput', 'roomNameInput', 'intervalSelect', 'apiKeyInput'].forEach(id => {
    document.getElementById(id).addEventListener('input', updateEndpointPreview);
    document.getElementById(id).addEventListener('change', updateEndpointPreview);
  });

  document.getElementById('copyConfigBtn').addEventListener('click', copyEsp32Config);
  document.getElementById('simPushBtn').addEventListener('click', simulateDhtPush);

  // Switch controls
  document.getElementById('switchLed1').addEventListener('change', (e) => updateControls({ led1: e.target.checked }));
  document.getElementById('switchLed2').addEventListener('change', (e) => updateControls({ led2: e.target.checked }));
  document.getElementById('switchLed3').addEventListener('change', (e) => updateControls({ led3: e.target.checked }));
  document.getElementById('switchFan').addEventListener('change', (e) => {
    updateControls({ fan: e.target.checked, fanAuto: false });
  });
  document.getElementById('saveAutoBtn').addEventListener('click', () => {
    updateControls({
      fanAuto: document.getElementById('fanAutoToggle').checked,
      fanThresholdC: parseFloat(document.getElementById('fanThresholdInput').value) || 28.0
    });
  });

  // Sign in / Logout
  document.getElementById('authBtn').addEventListener('click', async () => {
    if (authState.loggedIn) {
      await fetch('/api/auth/logout', { method: 'POST' });
      await refreshStatus();
    } else {
      document.getElementById('loginScreen').classList.remove('hidden');
      document.getElementById('dashboardShell').classList.add('hidden');
    }
  });

  document.getElementById('loginForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const username = document.getElementById('loginUser').value.trim();
    const password = document.getElementById('loginPass').value;
    const errEl = document.getElementById('loginError');
    errEl.textContent = '';

    const res = await fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password })
    });
    if (res.ok) {
      await refreshStatus();
    } else {
      const data = await res.json().catch(() => ({}));
      errEl.textContent = data.error || 'Sign in failed';
    }
  });
}

function formatTemp(valC) {
  if (valC === null || valC === undefined) return '--';
  const num = Number(valC);
  return (unitMode === 'F' ? (num * 9 / 5) + 32 : num).toFixed(1);
}

async function refreshStatus() {
  try {
    const res = await fetch('/api/status');
    if (!res.ok) return;
    const data = await res.json();
    renderAll(data);
  } catch (err) {
    console.warn('Status poll error:', err);
  }
}

function renderAll(data) {
  const online = Boolean(data.online);
  const conn = data.connection || {};
  const controls = data.controls || {};
  const latest = data.latest;
  const stats = data.stats || {};
  authState = data.auth || { loggedIn: false, username: null };

  const loginScreen = document.getElementById('loginScreen');
  const dashboardShell = document.getElementById('dashboardShell');
  if (authState.loggedIn) {
    loginScreen.classList.add('hidden');
    dashboardShell.classList.remove('hidden');
  } else {
    loginScreen.classList.remove('hidden');
    dashboardShell.classList.add('hidden');
  }

  // Navbar status & auth
  const navBadge = document.getElementById('navStatusBadge');
  const navText = document.getElementById('navStatusText');
  const cardBadge = document.getElementById('cardConnBadge');

  if (online) {
    navBadge.className = 'status-pill connected';
    navText.textContent = 'Connected';
    cardBadge.className = 'mini-badge online';
    cardBadge.textContent = 'Online';
  } else {
    navBadge.className = 'status-pill disconnected';
    navText.textContent = 'Disconnected';
    cardBadge.className = 'mini-badge offline';
    cardBadge.textContent = 'Offline';
  }

  document.getElementById('authBtn').textContent = authState.loggedIn
    ? `Logout (${authState.username})`
    : 'Login';

  // Populate connection inputs only if not actively focused
  syncInput('connMode', conn.mode);
  syncInput('deviceIdInput', conn.deviceId);
  syncInput('roomNameInput', conn.roomName);
  syncInput('intervalSelect', String(conn.intervalSec || 5));
  syncInput('apiKeyInput', conn.apiKey);

  document.getElementById('activeRoomText').textContent = conn.roomName || 'Master Bedroom';
  updateEndpointPreview(data.lanIp, data.port);

  // Render Switches
  renderSwitch('Led1', Boolean(controls.led1));
  renderSwitch('Led2', Boolean(controls.led2));
  renderSwitch('Led3', Boolean(controls.led3));
  renderSwitch('Fan', Boolean(controls.fan));

  const fanAutoEl = document.getElementById('fanAutoToggle');
  if (document.activeElement !== fanAutoEl) fanAutoEl.checked = Boolean(controls.fanAuto);
  syncInput('fanThresholdInput', Number(controls.fanThresholdC || 28.0).toFixed(1));

  // Render Bottom Metric Cards
  document.getElementById('tempUnit').textContent = `°${unitMode}`;
  if (latest) {
    document.getElementById('tempVal').textContent = formatTemp(latest.temperature);
    document.getElementById('humVal').textContent = Number(latest.humidity).toFixed(1);
    lastTimestamp = new Date(latest.timestamp);
    document.getElementById('lastTimestampText').textContent = lastTimestamp.toLocaleTimeString();
  }

  const tStats = stats.temperature || {};
  const hStats = stats.humidity || {};
  document.getElementById('tempMin').textContent = `${formatTemp(tStats.min)} °${unitMode}`;
  document.getElementById('tempAvg').textContent = `${formatTemp(tStats.avg)} °${unitMode}`;
  document.getElementById('tempMax').textContent = `${formatTemp(tStats.max)} °${unitMode}`;

  document.getElementById('humMin').textContent = hStats.min !== null && hStats.min !== undefined ? `${hStats.min} %` : '--';
  document.getElementById('humAvg').textContent = hStats.avg !== null && hStats.avg !== undefined ? `${hStats.avg} %` : '--';
  document.getElementById('humMax').textContent = hStats.max !== null && hStats.max !== undefined ? `${hStats.max} %` : '--';

  tickLastUpdateTimer();
}

function syncInput(id, value) {
  const el = document.getElementById(id);
  if (el && value !== undefined && document.activeElement !== el) {
    el.value = value;
  }
}

function renderSwitch(suffix, isOn) {
  const chk = document.getElementById(`switch${suffix}`);
  const badge = document.getElementById(`state${suffix}`);
  const card = document.getElementById(`card${suffix}`);
  const icon = document.getElementById(`icon${suffix}`);

  chk.checked = isOn;
  badge.textContent = isOn ? 'ON' : 'OFF';
  badge.className = `switch-state ${isOn ? 'on' : 'off'}`;
  card.classList.toggle('active', isOn);
  icon.classList.toggle('on', isOn);

  if (suffix === 'Fan') {
    document.getElementById('fanBladeSvg').classList.toggle('spinning', isOn);
  }
}

function tickLastUpdateTimer() {
  if (!lastTimestamp) return;
  const sec = Math.max(0, Math.floor((Date.now() - lastTimestamp.getTime()) / 1000));
  const el = document.getElementById('updateTimerVal');
  if (sec < 60) el.textContent = `${sec}s ago`;
  else if (sec < 3600) el.textContent = `${Math.floor(sec / 60)}m ${sec % 60}s`;
  else el.textContent = `${Math.floor(sec / 3600)}h ago`;
}

function updateEndpointPreview(lanIp, port) {
  const isLocalHost = window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1';
  const baseUrl = (!isLocalHost)
    ? window.location.origin
    : ((typeof lanIp === 'string' && lanIp) ? `http://${lanIp}:${port || 8080}` : window.location.origin);
  const telemetryUrl = `${baseUrl}/api/esp32/telemetry`;
  const commandUrl = `${baseUrl}/api/esp32/command`;
  document.getElementById('telemetryUrlText').textContent = telemetryUrl;
  document.getElementById('commandUrlText').textContent = commandUrl;

  const devId = document.getElementById('deviceIdInput').value || 'esp32-room-01';
  const roomName = document.getElementById('roomNameInput').value || 'Master Bedroom';
  const interval = document.getElementById('intervalSelect').value || '5';
  const apiKey = document.getElementById('apiKeyInput').value || 'sr-esp32-key-2026';

  document.getElementById('configPreview').textContent =
`const char* DEVICE_ID      = "${devId}";
const char* ROOM_NAME      = "${roomName}";
const char* DEVICE_API_KEY = "${apiKey}";
const char* TELEMETRY_URL  = "${telemetryUrl}";
const char* COMMAND_URL    = "${commandUrl}?deviceId=${devId}";
const unsigned long INTERVAL_MS = ${Number(interval) * 1000};`;
}

async function copyEsp32Config() {
  const text = document.getElementById('configPreview').textContent;
  try {
    await navigator.clipboard.writeText(text);
    const fb = document.getElementById('copyFeedback');
    fb.textContent = 'ESP32 configuration copied to clipboard!';
    setTimeout(() => { fb.textContent = ''; }, 2500);
  } catch (err) {
    alert('Copy failed: ' + err);
  }
}

async function sendConnection(action) {
  const body = {
    action,
    mode: document.getElementById('connMode').value,
    deviceId: document.getElementById('deviceIdInput').value.trim(),
    roomName: document.getElementById('roomNameInput').value.trim(),
    intervalSec: parseInt(document.getElementById('intervalSelect').value, 10) || 5,
    apiKey: document.getElementById('apiKeyInput').value.trim()
  };

  const res = await fetch('/api/connection', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });
  if (res.ok) {
    const fb = document.getElementById('connFeedback');
    fb.textContent = action === 'connect' ? 'ESP32 connection activated.' : 'ESP32 disconnected.';
    setTimeout(() => { fb.textContent = ''; }, 2500);
    await refreshStatus();
  }
}

async function updateControls(patch) {
  await fetch('/api/controls', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(patch)
  });
  await refreshStatus();
}

async function simulateDhtPush() {
  const temp = (24 + Math.random() * 7).toFixed(1);
  const hum = (48 + Math.random() * 20).toFixed(1);
  const apiKey = document.getElementById('apiKeyInput').value.trim();
  const deviceId = document.getElementById('deviceIdInput').value.trim();
  const roomName = document.getElementById('roomNameInput').value.trim();

  await fetch('/api/esp32/telemetry', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-API-Key': apiKey
    },
    body: JSON.stringify({
      deviceId,
      roomName,
      temperature: parseFloat(temp),
      humidity: parseFloat(hum)
    })
  });
  await refreshStatus();
}
