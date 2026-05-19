(function () {
  "use strict";

  // ── Setup marked ────────────────────────────────────────────────────────
  if (typeof marked !== "undefined") {
    if (typeof marked.use === "function") {
      marked.use({ breaks: true, gfm: true });
    } else if (typeof marked.setOptions === "function") {
      marked.setOptions({ breaks: true, gfm: true });
    }
  }

  function toHtml(text) {
    try {
      if (typeof marked !== "undefined") {
        return typeof marked.parse === "function"
          ? marked.parse(text)
          : marked(text);
      }
    } catch (e) {}
    return text
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .split(/\n\n+/).map(function(p){ return "<p>" + p.replace(/\n/g, "<br>") + "</p>"; }).join("");
  }

  // ── DOM refs ─────────────────────────────────────────────────────────────
  var messagesEl = document.getElementById("messages");
  var userInput  = document.getElementById("userInput");
  var sendBtn    = document.getElementById("sendBtn");
  var sendLabel  = document.getElementById("sendLabel");
  var statusBar  = document.getElementById("statusBar");
  var statusText = document.getElementById("statusText");
  var clearBtn   = document.getElementById("clearBtn");

  var missing = ["messages","userInput","sendBtn","sendLabel","statusBar","statusText","clearBtn"]
    .filter(function(id){ return !document.getElementById(id); });
  if (missing.length) {
    document.body.insertAdjacentHTML("afterbegin",
      "<div style='background:red;color:white;padding:10px;font-size:14px'>" +
      "JS error: missing elements: " + missing.join(", ") + "</div>");
    return;
  }

  var history   = [];
  var streaming = false;

  // ── Helpers ──────────────────────────────────────────────────────────────
  function setStatus(text) {
    if (text) { statusBar.style.display = "flex"; statusText.textContent = text; }
    else       { statusBar.style.display = "none"; }
  }

  function setBusy(busy) {
    streaming = busy;
    sendBtn.disabled = busy;
    sendLabel.textContent = busy ? "…" : "Ask";
    userInput.disabled = busy;
  }

  function appendMsg(role, content) {
    var welcome = messagesEl.querySelector(".welcome-message");
    if (welcome) welcome.remove();

    var msg    = document.createElement("div");
    msg.className = "message " + role;

    var av = document.createElement("div");
    av.className = "avatar";
    av.textContent = role === "user" ? "You" : "🍁";

    var bubble = document.createElement("div");
    bubble.className = "bubble";

    if (role === "assistant") {
      bubble.innerHTML = toHtml(content);
      bubble.querySelectorAll("a").forEach(function(a){
        a.target = "_blank"; a.rel = "noopener noreferrer";
      });
    } else {
      bubble.textContent = content;
    }

    msg.appendChild(av);
    msg.appendChild(bubble);
    messagesEl.appendChild(msg);
    messagesEl.scrollTop = messagesEl.scrollHeight;
    return bubble;
  }

  function showError(text) {
    setBusy(false);
    setStatus(null);
    appendMsg("assistant", "**Error:** " + text);
  }

  // ── SSE line parser ───────────────────────────────────────────────────────
  // Shared by both XHR and fetch paths
  function processLines(lines, state) {
    lines.forEach(function(line) {
      if (!line.startsWith("data: ")) return;
      var raw = line.slice(6).trim();
      if (!raw) return;
      var evt;
      try { evt = JSON.parse(raw); } catch(e) { return; }

      if (evt.type === "status") {
        setStatus(evt.text);
      } else if (evt.type === "chunk") {
        setStatus(null);
        state.fullText += evt.content;
        if (!state.bubble) {
          state.bubble = appendMsg("assistant", state.fullText);
        } else {
          state.bubble.innerHTML = toHtml(state.fullText);
          state.bubble.querySelectorAll("a").forEach(function(a){
            a.target = "_blank"; a.rel = "noopener noreferrer";
          });
          messagesEl.scrollTop = messagesEl.scrollHeight;
        }
      } else if (evt.type === "error") {
        showError(evt.text);
      } else if (evt.type === "done") {
        setBusy(false); setStatus(null);
      }
    });
  }

  // ── XHR-based send (works in Safari + all browsers) ──────────────────────
  function send(text) {
    var trimmed = (text || "").trim();
    if (!trimmed || streaming) return;

    appendMsg("user", trimmed);
    history.push({ role: "user", content: trimmed });
    userInput.value = "";
    userInput.style.height = "";
    setBusy(true);
    setStatus("Searching CRA & CanLII…");

    var state    = { bubble: null, fullText: "" };
    var consumed = 0;  // how many chars of responseText we've already parsed
    var buf      = "";

    var xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/chat", true);
    xhr.setRequestHeader("Content-Type", "application/json");

    // onprogress fires incrementally in all browsers including Safari
    xhr.onprogress = function() {
      var newChunk = xhr.responseText.slice(consumed);
      consumed = xhr.responseText.length;

      buf += newChunk;
      var lines = buf.split("\n");
      buf = lines.pop(); // keep incomplete last line in buffer
      processLines(lines, state);
    };

    xhr.onload = function() {
      // Flush any remaining buffered data
      var remaining = xhr.responseText.slice(consumed);
      if (remaining) {
        buf += remaining;
        var lines = buf.split("\n");
        buf = "";
        processLines(lines, state);
      }
      if (state.fullText) history.push({ role: "assistant", content: state.fullText });
      setBusy(false);
      setStatus(null);
      userInput.focus();
    };

    xhr.onerror = function() {
      showError("Connection failed. Is the server running?");
      if (state.fullText) history.push({ role: "assistant", content: state.fullText });
      setBusy(false);
      setStatus(null);
      userInput.focus();
    };

    xhr.ontimeout = function() {
      showError("Request timed out.");
      setBusy(false);
      setStatus(null);
      userInput.focus();
    };

    xhr.timeout = 120000; // 2 min — Ollama can be slow on CPU

    xhr.send(JSON.stringify({
      message: trimmed,
      history: history.slice(0, -1),
      model: "llama3.2"
    }));
  }

  // ── Events ────────────────────────────────────────────────────────────────
  sendBtn.addEventListener("click", function() { send(userInput.value); });

  userInput.addEventListener("keydown", function(e) {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(userInput.value); }
  });

  userInput.addEventListener("input", function() {
    userInput.style.height = "auto";
    userInput.style.height = Math.min(userInput.scrollHeight, 150) + "px";
  });

  clearBtn.addEventListener("click", function() {
    history = [];
    messagesEl.innerHTML =
      '<div class="welcome-message">' +
        '<h2>Ask any Canadian tax question</h2>' +
        '<p>Your local Ollama AI searches CRA publications and CanLII court decisions in real time.</p>' +
      '</div>';
  });

  document.querySelectorAll(".example-btn").forEach(function(btn) {
    btn.addEventListener("click", function() { send(btn.textContent.trim()); });
  });

})();
