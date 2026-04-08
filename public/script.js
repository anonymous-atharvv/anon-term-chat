// ── State ──────────────────────────────────────────────────
let state = 'SET_USERNAME'; // SET_USERNAME -> SET_ROOM -> CHAT
let username = '';
let room     = '';
let lastMessageId = 0;
let pollTimer     = null;
let consecutiveErrors = 0;
const MAX_ERRORS = 5;       // after this many fails, warn user
const POLL_INTERVAL = 1000; // ms between polls

const outputDiv  = document.getElementById('output');
const inputField = document.getElementById('cmd-input');
const promptSpan = document.getElementById('prompt');

// ── Terminal helpers ────────────────────────────────────────
function writeLine(text, className = '') {
    const div = document.createElement('div');
    div.classList.add('line');
    if (className) div.classList.add(className);
    div.innerHTML = text;
    outputDiv.appendChild(div);
    outputDiv.scrollTop = outputDiv.scrollHeight;
}

function renderMessage(data) {
    const msgDiv = document.createElement('div');
    msgDiv.classList.add('line');

    if (data.type === 'system') {
        msgDiv.classList.add('system-msg');
        msgDiv.textContent = `[SYSTEM] ${data.text}`;
    } else {
        msgDiv.classList.add('chat-msg');

        const timeSpan = document.createElement('span');
        timeSpan.classList.add('timestamp');
        timeSpan.textContent = `[${data.timestamp}] `;

        const userSpan = document.createElement('span');
        userSpan.classList.add('username');
        userSpan.textContent = `<${data.username}> `;

        const textSpan = document.createElement('span');
        textSpan.textContent = data.text;

        msgDiv.appendChild(timeSpan);
        msgDiv.appendChild(userSpan);
        msgDiv.appendChild(textSpan);
    }

    outputDiv.appendChild(msgDiv);
    outputDiv.scrollTop = outputDiv.scrollHeight;
}

// ── Polling — FIX #4: proper reconnect logic ────────────────
function startPolling() {
    if (pollTimer) clearTimeout(pollTimer);
    schedulePoll();
}

function stopPolling() {
    if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
}

function schedulePoll() {
    // If too many errors in a row, back off to 5 seconds
    const delay = consecutiveErrors >= MAX_ERRORS ? 5000 : POLL_INTERVAL;
    pollTimer = setTimeout(doPoll, delay);
}

async function doPoll() {
    try {
        const url = `/api/poll?room=${encodeURIComponent(room)}&since_id=${lastMessageId}`;
        const res = await fetch(url, { signal: AbortSignal.timeout(5000) }); // 5s timeout

        if (res.ok) {
            const messages = await res.json();

            // If we had errors before, announce recovery
            if (consecutiveErrors >= MAX_ERRORS) {
                writeLine('[CONNECTION RESTORED]', 'system-msg');
            }
            consecutiveErrors = 0;

            messages.forEach(msg => {
                if (msg.id > lastMessageId) {
                    lastMessageId = msg.id;
                    renderMessage(msg);
                }
            });
        } else {
            handlePollError(`Server returned ${res.status}`);
        }
    } catch (err) {
        handlePollError(err.message);
    }

    // Always reschedule — never silently stop
    if (pollTimer !== null) schedulePoll();
}

function handlePollError(reason) {
    consecutiveErrors++;
    if (consecutiveErrors === MAX_ERRORS) {
        writeLine(`[CONNECTION LOST — retrying every 5s… reason: ${reason}]`, 'system-msg');
    }
}

// ── Input ───────────────────────────────────────────────────
inputField.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
        const val = inputField.value.trim();
        inputField.value = '';
        if (val) processInput(val);
    }
});

async function processInput(val) {
    if (state === 'SET_USERNAME') {
        username = val;
        state    = 'SET_ROOM';
        writeLine(`> username set to: ${escapeHtml(username)}`);
        promptSpan.textContent = 'enter room:';

    } else if (state === 'SET_ROOM') {
        room  = val;
        state = 'CHAT';
        writeLine(`> joining room: ${escapeHtml(room)}…`);

        try {
            await fetch(`/api/join?username=${encodeURIComponent(username)}&room=${encodeURIComponent(room)}`);
        } catch (_) { /* server may not be up yet; poll will recover */ }

        startPolling();
        promptSpan.textContent = `${username}@${room}:~$`;

    } else if (state === 'CHAT') {
        if (val === '/clear') { outputDiv.innerHTML = ''; return; }
        if (val === '/exit')  { stopPolling(); location.reload(); return; }
        if (val === '/help') {
            writeLine('Commands: /clear  /exit  /help', 'system-msg');
            return;
        }

        try {
            const res = await fetch('/api/send', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ room, username, text: val }),
                signal: AbortSignal.timeout(5000),
            });
            if (!res.ok) {
                const err = await res.json().catch(() => ({}));
                writeLine(`[ERROR] ${err.error || 'Failed to send'}`, 'system-msg');
            }
        } catch (e) {
            writeLine(`[ERROR] Could not reach server: ${e.message}`, 'system-msg');
        }
    }
}

// ── Security: escape user-supplied text in HTML contexts ────
function escapeHtml(str) {
    return str
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}

// ── Misc ────────────────────────────────────────────────────
document.addEventListener('click', () => inputField.focus());
