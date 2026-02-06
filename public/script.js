// State management
let state = 'SET_USERNAME'; // SET_USERNAME -> SET_ROOM -> CHAT
let username = '';
let room = '';
let lastMessageId = 0;
let pollInterval = null;

const outputDiv = document.getElementById('output');
const inputField = document.getElementById('cmd-input');
const promptSpan = document.getElementById('prompt');

// Helper to write lines to terminal
function writeLine(text, className = '') {
    const div = document.createElement('div');
    div.classList.add('line');
    if (className) div.classList.add(className);

    // Allow HTML for color logic if needed, but textContent is safer for user input
    // We'll construct innerHTML manually for timestamp coloring
    // OR just use textContent and classes.

    // For this simple app, let's use innerHTML carefully or structured elements
    // The previous code used templates.
    div.innerHTML = text;

    outputDiv.appendChild(div);
    outputDiv.scrollTop = outputDiv.scrollHeight;
}

// Polling logic
async function startPolling() {
    if (pollInterval) clearInterval(pollInterval);
    pollInterval = setInterval(async () => {
        try {
            const res = await fetch(`/api/poll?room=${encodeURIComponent(room)}&since_id=${lastMessageId}`);
            if (res.ok) {
                const messages = await res.json();
                messages.forEach(msg => {
                    if (msg.id > lastMessageId) {
                        lastMessageId = msg.id;
                        renderMessage(msg);
                    }
                });
            }
        } catch (e) {
            console.error("Poll error", e);
        }
    }, 1000); // Poll every 1 second
}

function renderMessage(data) {
    const msgDiv = document.createElement('div');
    if (data.type === 'system') {
        msgDiv.classList.add('system-msg');
        msgDiv.textContent = `[SYSTEM] ${data.text}`;
    } else {
        msgDiv.classList.add('chat-msg');

        const timeSpan = document.createElement('span');
        timeSpan.classList.add('timestamp');
        timeSpan.textContent = `[${data.timestamp}]`;

        const userSpan = document.createElement('span');
        userSpan.classList.add('username');
        userSpan.textContent = `<${data.username}>`;

        const textSpan = document.createElement('span');
        textSpan.textContent = ` ${data.text}`;

        msgDiv.appendChild(timeSpan);
        msgDiv.appendChild(userSpan);
        msgDiv.appendChild(textSpan);
    }

    // Use writeLine wrapper or append directly
    // writeLine uses innerHTML if we pass string, or we can just append if we modify writeLine
    // Let's modify writeLine to accept an element OR string
    // But for minimal changes, let's just use writeLine for layout and append manually
    // easier: just append to outputDiv directly here as writeLine does a bit more.
    // Actually writeLine adds .line class. Let's replicate that.
    msgDiv.classList.add('line');
    outputDiv.appendChild(msgDiv);
    outputDiv.scrollTop = outputDiv.scrollHeight;
}

// Input handling
inputField.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
        const val = inputField.value.trim();
        inputField.value = '';

        if (!val) return;

        processInput(val);
    }
});

async function processInput(val) {
    if (state === 'SET_USERNAME') {
        if (val.length < 1) {
            writeLine('Username cannot be empty.');
            return;
        }
        username = val;
        state = 'SET_ROOM';
        writeLine(`> username set to: ${username}`);
        promptSpan.textContent = "enter room:";
    } else if (state === 'SET_ROOM') {
        if (val.length < 1) {
            writeLine('Room name cannot be empty.');
            return;
        }
        room = val;
        state = 'CHAT';
        writeLine(`> joining room: ${room}...`);

        // Call join API
        await fetch(`/api/join?username=${encodeURIComponent(username)}&room=${encodeURIComponent(room)}`);

        startPolling();
        promptSpan.textContent = `${username}@${room}:~$`;
    } else if (state === 'CHAT') {
        if (val === '/clear') {
            outputDiv.innerHTML = '';
            // Re-add welcome? Nah.
            return;
        }
        if (val === '/exit') {
            location.reload();
            return;
        }

        // Send message
        await fetch('/api/send', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ room, username, text: val })
        });

        // We don't render immediately; we wait for poll to confirm it (simulates network/consistency)
        // OR we can optimistic render. Let's wait for poll to simplify.
    }
}

// Focus input on click anywhere
document.addEventListener('click', () => {
    inputField.focus();
});
