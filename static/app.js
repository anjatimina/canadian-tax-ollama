const messagesEl = document.getElementById("messages");
const userInput = document.getElementById("userInput");
const sendBtn = document.getElementById("sendBtn");
const sendLabel = document.getElementById("sendLabel");
const statusBar = document.getElementById("statusBar");
const statusText = document.getElementById("statusText");
const clearBtn = document.getElementById("clearBtn");
let history = [];
let isStreaming = false;

marked.setOptions({ breaks: true, gfm: true });

// ── UI helpers ────────────────────────────────────────────────────────────
function setStatus(text) {
  if (text) {
    statusBar.style.display = "flex";
    statusText.textContent = text;
  } else {
    statusBar.style.display = "none";
  }
}

function setLoading(loading) {
  isStreaming = loading;
  sendBtn.disabled = loading;
  sendLabel.textContent = loading ? "..." : "Ask";
  userInput.disabled = loading;
}

function appendMessage(role, content) {
  document.querySelector(".welcome-message")?.remove();

  const msgEl = document.createElement("div");
  msgEl.className = `message ${role}`;

  const avatarEl = document.createElement("div");
  avatarEl.className = "avatar";
  avatarEl.textContent = role === "user" ? "You" : "🍁";

  const bubbleEl = document.createElement("div");
  bubbleEl.className = "bubble";

  if (role === "assistant") {
    bubbleEl.innerHTML = marked.parse(content);
    bubbleEl.querySelectorAll("a").forEach(a => {
      a.target = "_blank";
      a.rel = "noopener noreferrer";
    });
  } else {
    bubbleEl.textContent = content;
  }

  msgEl.appendChild(avatarEl);
  msgEl.appendChild(bubbleEl);
  messagesEl.appendChild(msgEl);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return bubbleEl;
}

// ── Send message ──────────────────────────────────────────────────────────
async function sendMessage(text) {
  const trimmed = text.trim();
  if (!trimmed || isStreaming) return;

  appendMessage("user", trimmed);
  history.push({ role: "user", content: trimmed });
  userInput.value = "";
  userInput.style.height = "";

  setLoading(true);
  setStatus("Searching CRA publications and CanLII case law...");

  let assistantBubble = null;
  let fullAnswer = "";

  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message: trimmed,
        history: history.slice(0, -1),
        model: "llama3.2",
      }),
    });

    if (!response.ok) throw new Error(`Server error: ${response.status}`);

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop();

      for (const line of lines) {
        if (!line.startsWith("data: ")) continue;
        const raw = line.slice(6).trim();
        if (!raw) continue;

        let event;
        try { event = JSON.parse(raw); } catch { continue; }

        if (event.type === "status") {
          setStatus(event.text);
        } else if (event.type === "chunk") {
          setStatus(null);
          fullAnswer += event.content;
          if (!assistantBubble) {
            assistantBubble = appendMessage("assistant", fullAnswer);
          } else {
            assistantBubble.innerHTML = marked.parse(fullAnswer);
            assistantBubble.querySelectorAll("a").forEach(a => {
              a.target = "_blank";
              a.rel = "noopener noreferrer";
            });
            messagesEl.scrollTop = messagesEl.scrollHeight;
          }
        } else if (event.type === "error") {
          setStatus(null);
          appendMessage("assistant", `**Error:** ${event.text}`);
        } else if (event.type === "done") {
          setStatus(null);
        }
      }
    }
  } catch (err) {
    setStatus(null);
    appendMessage("assistant", `**Connection error:** ${err.message}`);
  }

  if (fullAnswer) {
    history.push({ role: "assistant", content: fullAnswer });
  }

  setLoading(false);
  setStatus(null);
  userInput.focus();
}

// ── Event listeners ───────────────────────────────────────────────────────
sendBtn.addEventListener("click", () => sendMessage(userInput.value));

userInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendMessage(userInput.value);
  }
});

userInput.addEventListener("input", () => {
  userInput.style.height = "auto";
  userInput.style.height = Math.min(userInput.scrollHeight, 150) + "px";
});

clearBtn.addEventListener("click", () => {
  history = [];
  messagesEl.innerHTML = `
    <div class="welcome-message">
      <h2>Ask any Canadian tax question</h2>
      <p>Your local Ollama AI searches CRA publications and CanLII court decisions in real time, then synthesizes a direct, honest answer with citations.</p>
      <p>Completely private — all processing happens on your machine.</p>
    </div>`;
});

document.querySelectorAll(".example-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    if (isStreaming) return;
    sendMessage(btn.textContent);
  });
});
