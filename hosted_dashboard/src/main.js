import { createClient } from "@supabase/supabase-js";
import QRCode from "qrcode";
import "./style.css";

const supabaseUrl = import.meta.env.VITE_SUPABASE_URL;
const supabaseKey = import.meta.env.VITE_SUPABASE_ANON_KEY;
const authStatus = document.querySelector("#auth-status");
const authMessage = document.querySelector("#auth-message");
const accountPanel = document.querySelector("#account-panel");
const authPanel = document.querySelector("#auth-panel");

if (!supabaseUrl || !supabaseKey) {
  authStatus.textContent = "Configurazione mancante: imposta le variabili VITE_SUPABASE_URL e VITE_SUPABASE_ANON_KEY.";
  document.querySelector("#auth-form").hidden = true;
} else {
  const supabase = createClient(supabaseUrl, supabaseKey, {
    auth: {
      storage: window.localStorage,
      persistSession: true,
      autoRefreshToken: true,
      detectSessionInUrl: true,
    },
  });

  let mfaFactorId = "";
  let mfaChallengeId = "";
  let activeConversationId = "";
  let shownUserId = "";

  async function showAccount(user, force = false) {
    if (!force && shownUserId === user.id) return;
    shownUserId = user.id;
    authPanel.hidden = true;
    accountPanel.hidden = false;
    document.querySelector("#account-email").textContent = user.email || "";
    document.querySelector("#invite-panel").hidden = true;
    document.querySelector("#remote-panel").hidden = true;
    document.querySelector("#admin-mfa").hidden = true;
    document.querySelector("#mfa-setup").hidden = true;
    document.querySelector("#mfa-qr").removeAttribute("src");
    document.querySelector("#mfa-secret").textContent = "";
    mfaFactorId = "";
    mfaChallengeId = "";

    const { data, error } = await supabase
      .from("profiles")
      .select("role")
      .eq("id", user.id)
      .single();
    if (error) {
      shownUserId = "";
      document.querySelector("#account-role").textContent =
        "Profilo non disponibile. Riprova tra poco.";
      return;
    }

    const isAdmin = data.role === "admin";
    document.querySelector("#account-role").textContent = isAdmin
      ? "Ruolo: amministratore"
      : "Ruolo: utente — chat privata, senza accesso al PC";
    document.querySelector("#admin-mfa").hidden = !isAdmin;
    await loadConversations(user.id);
    if (!isAdmin) return;

    const { data: assurance } = await supabase.auth.mfa.getAuthenticatorAssuranceLevel();
    const isMfaVerified = assurance?.currentLevel === "aal2";
    document.querySelector("#mfa-message").textContent = isMfaVerified
      ? "MFA verificata per questa sessione."
      : "Verifica MFA per abilitare le funzioni amministrative.";
    document.querySelector("#invite-panel").hidden = !isMfaVerified;
    document.querySelector("#remote-panel").hidden = !isMfaVerified;
  }

  supabase.auth.onAuthStateChange((_event, session) => {
    queueMicrotask(() => {
      if (session?.user) void showAccount(session.user);
      else {
        accountPanel.hidden = true;
        authPanel.hidden = false;
        activeConversationId = "";
        shownUserId = "";
      }
    });
  });

  document.querySelector("#auth-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const email = document.querySelector("#email").value.trim();
    const password = document.querySelector("#password").value;
    authMessage.textContent = "Accesso in corso…";
    const { error } = await supabase.auth.signInWithPassword({ email, password });
    authMessage.textContent = error ? error.message : "";
  });

  document.querySelector("#logout-button").addEventListener("click", async () => {
    const { error } = await supabase.auth.signOut({ scope: "local" });
    if (error) {
      document.querySelector("#auth-message").textContent = error.message;
      return;
    }
    authPanel.hidden = false;
    accountPanel.hidden = true;
    document.querySelector("#site-qr").hidden = true;
  });

  document.querySelector("#site-qr-button").addEventListener("click", async () => {
    const image = document.querySelector("#site-qr");
    try {
      image.src = await QRCode.toDataURL(window.location.origin, {
        width: 240,
        margin: 1,
        errorCorrectionLevel: "M",
      });
      image.hidden = false;
    } catch (error) {
      document.querySelector("#site-qr-message").textContent =
        `QR non disponibile: ${error.message}`;
    }
  });

  async function loadConversations(userId) {
    const list = document.querySelector("#conversation-list");
    const { data: conversations, error } = await supabase
      .from("conversations")
      .select("id, title")
      .eq("owner_id", userId)
      .order("created_at", { ascending: false });
    if (error) {
      document.querySelector("#messages").textContent =
        "Impossibile caricare le chat: " + error.message;
      return;
    }

    list.replaceChildren();
    for (const conversation of conversations) {
      const option = document.createElement("option");
      option.value = conversation.id;
      option.textContent = conversation.title;
      list.append(option);
    }
    if (!conversations.length) {
      await createConversation(userId);
      return;
    }
    const selected = conversations.find((item) => item.id === activeConversationId)
      || conversations[0];
    activeConversationId = selected.id;
    list.value = activeConversationId;
    await loadMessages();
  }

  async function createConversation(userId) {
    const { data, error } = await supabase
      .from("conversations")
      .insert({ owner_id: userId, title: "Nuova chat" })
      .select("id, title")
      .single();
    if (error) {
      document.querySelector("#messages").textContent =
        "Impossibile creare una chat: " + error.message;
      return;
    }
    activeConversationId = data.id;
    const option = document.createElement("option");
    option.value = data.id;
    option.textContent = data.title;
    document.querySelector("#conversation-list").prepend(option);
    document.querySelector("#conversation-list").value = data.id;
    document.querySelector("#messages").replaceChildren();
  }

  function renderMessages(messages) {
    const panel = document.querySelector("#messages");
    panel.replaceChildren();
    for (const message of messages) {
      const article = document.createElement("article");
      article.className = `message-item ${message.role}`;
      const label = document.createElement("strong");
      label.textContent = message.role === "user" ? "Tu" : "JARVIS";
      const content = document.createElement("p");
      content.textContent = message.content;
      article.append(label, content);
      panel.append(article);
    }
    panel.scrollTop = panel.scrollHeight;
  }

  async function loadMessages() {
    if (!activeConversationId) return;
    const { data, error } = await supabase
      .from("messages")
      .select("role, content")
      .eq("conversation_id", activeConversationId)
      .order("created_at", { ascending: true });
    if (error) {
      document.querySelector("#messages").textContent =
        "Impossibile caricare i messaggi: " + error.message;
      return;
    }
    renderMessages(data);
  }

  document.querySelector("#conversation-list").addEventListener("change", async (event) => {
    activeConversationId = event.target.value;
    await loadMessages();
  });

  document.querySelector("#new-chat").addEventListener("click", async () => {
    const { data: userData, error } = await supabase.auth.getUser();
    if (error || !userData.user) {
      document.querySelector("#chat-message").textContent =
        error?.message || "Accedi di nuovo per creare una chat.";
      return;
    }
    await createConversation(userData.user.id);
  });

  document.querySelector("#chat-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const input = document.querySelector("#chat-input");
    const button = document.querySelector("#chat-send");
    const text = input.value.trim();
    if (!text || !activeConversationId) return;
    document.querySelector("#chat-message").textContent = "";
    button.disabled = true;
    const { data: sessionData } = await supabase.auth.getSession();
    try {
      const response = await fetch("/.netlify/functions/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${sessionData.session?.access_token || ""}`,
        },
        body: JSON.stringify({ conversationId: activeConversationId, text }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Invio non riuscito.");
      input.value = "";
      await loadMessages();
    } catch (error) {
      document.querySelector("#chat-message").textContent = error.message;
      await loadMessages();
    } finally {
      button.disabled = false;
    }
  });

  const chatMicButton = document.querySelector("#chat-mic");
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRecognition) {
    chatMicButton.disabled = true;
    chatMicButton.title = "Riconoscimento vocale non supportato da questo browser.";
  } else {
    let recognition = null;
    chatMicButton.addEventListener("click", () => {
      if (recognition) {
        recognition.stop();
        return;
      }

      recognition = new SpeechRecognition();
      recognition.lang = navigator.language || "it-IT";
      recognition.interimResults = false;
      recognition.maxAlternatives = 1;
      chatMicButton.textContent = "Stop";
      chatMicButton.setAttribute("aria-pressed", "true");
      document.querySelector("#chat-message").textContent = "Ascolto…";

      recognition.onresult = (event) => {
        const transcript = Array.from(event.results)
          .filter((result) => result.isFinal)
          .map((result) => result[0].transcript)
          .join(" ")
          .trim();
        if (!transcript) return;
        const input = document.querySelector("#chat-input");
        input.value = `${input.value.trim()} ${transcript}`.trim();
        document.querySelector("#chat-form").requestSubmit();
      };
      recognition.onerror = (event) => {
        if (event.error !== "no-speech" && event.error !== "aborted") {
          document.querySelector("#chat-message").textContent =
            `Riconoscimento vocale non riuscito: ${event.error}.`;
        }
      };
      recognition.onend = () => {
        recognition = null;
        chatMicButton.textContent = "Parla";
        chatMicButton.setAttribute("aria-pressed", "false");
      };

      try {
        recognition.start();
      } catch (error) {
        recognition = null;
        chatMicButton.textContent = "Parla";
        chatMicButton.setAttribute("aria-pressed", "false");
        document.querySelector("#chat-message").textContent =
          `Microfono non avviato: ${error.message}`;
      }
    });
  }

  document.querySelector("#mfa-button").addEventListener("click", async () => {
    const message = document.querySelector("#mfa-message");
    const { data: factors, error: listError } = await supabase.auth.mfa.listFactors();
    if (listError) {
      message.textContent = listError.message;
      return;
    }

    const verified = factors.totp.find((factor) => factor.status === "verified");
    if (verified) {
      mfaFactorId = verified.id;
      const { data: challenge, error } = await supabase.auth.mfa.challenge({
        factorId: mfaFactorId,
      });
      if (error) {
        message.textContent = error.message;
        return;
      }
      mfaChallengeId = challenge.id;
      document.querySelector("#mfa-setup").hidden = false;
      document.querySelector("#mfa-qr").hidden = true;
      document.querySelector("#mfa-secret").textContent =
        "Inserisci il codice corrente della tua app autenticatore.";
      return;
    }

    const { data, error } = await supabase.auth.mfa.enroll({ factorType: "totp" });
    if (error) {
      message.textContent = error.message;
      return;
    }
    mfaFactorId = data.id;
    document.querySelector("#mfa-qr").src = data.totp.qr_code;
    document.querySelector("#mfa-qr").hidden = false;
    document.querySelector("#mfa-secret").textContent = data.totp.secret;
    document.querySelector("#mfa-setup").hidden = false;
  });

  document.querySelector("#mfa-verify").addEventListener("click", async () => {
    const code = document.querySelector("#mfa-code").value.trim();
    const message = document.querySelector("#mfa-message");
    let challengeId = mfaChallengeId;
    if (!challengeId) {
      const { data, error } = await supabase.auth.mfa.challenge({
        factorId: mfaFactorId,
      });
      if (error) {
        message.textContent = error.message;
        return;
      }
      challengeId = data.id;
    }
    const { error } = await supabase.auth.mfa.verify({
      factorId: mfaFactorId,
      challengeId,
      code,
    });
    message.textContent = error ? error.message : "MFA attiva.";
    if (!error) {
      document.querySelector("#mfa-setup").hidden = true;
      document.querySelector("#mfa-qr").removeAttribute("src");
      document.querySelector("#mfa-secret").textContent = "";
      document.querySelector("#mfa-code").value = "";
      mfaChallengeId = "";
      const { data } = await supabase.auth.getUser();
      if (data.user) await showAccount(data.user, true);
    }
  });

  document.querySelector("#invite-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const message = document.querySelector("#invite-message");
    try {
      const { data: sessionData } = await supabase.auth.getSession();
      const response = await fetch("/.netlify/functions/admin-invite", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${sessionData.session?.access_token || ""}`,
        },
        body: JSON.stringify({ email: document.querySelector("#invite-email").value.trim() }),
      });
      const result = await response.json();
      message.textContent = response.ok
        ? "Invito inviato."
        : (result.error || "Invito non riuscito.");
    } catch (error) {
      message.textContent = `Invito non riuscito: ${error.message}`;
    }
  });

  let remoteCommandActive = false;

  async function sendRemoteCommand(kind, payload = {}) {
    if (remoteCommandActive) throw new Error("Un comando remoto è già in esecuzione.");
    remoteCommandActive = true;
    const message = document.querySelector("#remote-message");
    try {
      const { data: sessionData } = await supabase.auth.getSession();
      const accessToken = sessionData.session?.access_token || "";
      const queued = await fetch("/.netlify/functions/remote-command", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${accessToken}`,
        },
        body: JSON.stringify({ kind, payload }),
      });
      const queuedResult = await queued.json();
      if (!queued.ok) throw new Error(queuedResult.error || "Comando remoto rifiutato.");

      message.textContent = "In attesa del PC JARVIS…";
      for (let attempt = 0; attempt < 180; attempt += 1) {
        await new Promise((resolve) => setTimeout(resolve, 1000));
        const { data: result, error } = await supabase.rpc(
          "consume_hosted_command_result",
          { p_command_id: queuedResult.id },
        );
        if (error) throw new Error(error.message);
        if (!result) throw new Error("Comando remoto non trovato.");
        if (result.status === "completed") {
          if (!result.result?.ok) throw new Error(result.result?.error || "Comando non completato.");
          message.textContent = result.result.text || "Comando completato.";
          return result.result;
        }
        if (result.status !== "pending" && result.status !== "processing") {
          throw new Error("Stato del comando remoto non riconosciuto.");
        }
      }
      throw new Error("PC non raggiunto entro 3 minuti. Verifica che JARVIS sia avviato.");
    } finally {
      remoteCommandActive = false;
    }
  }

  async function runRemote(kind, payload, onResult = () => {}) {
    const message = document.querySelector("#remote-message");
    try {
      const result = await sendRemoteCommand(kind, payload);
      onResult(result);
    } catch (error) {
      message.textContent = error.message;
    }
  }

  const remotePages = Array.from(document.querySelectorAll(".remote-page"));
  document.querySelectorAll(".remote-tab").forEach((button) => {
    button.addEventListener("click", () => {
      const activePage = button.dataset.remotePage;
      remotePages.forEach((page) => {
        page.hidden = page.id !== activePage;
      });
      document.querySelectorAll(".remote-tab").forEach((tab) => {
        tab.classList.toggle("active", tab === button);
      });
    });
  });

  document.querySelector("#remote-chat-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const input = document.querySelector("#remote-chat-input");
    const text = input.value.trim();
    if (!text) return;
    await runRemote("assistant_message", { text }, () => { input.value = ""; });
  });

  const mousePad = document.querySelector("#remote-mouse-pad");
  let mouseGesture = null;
  mousePad.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    mousePad.setPointerCapture(event.pointerId);
    mouseGesture = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      moved: false,
      dx: 0,
      dy: 0,
    };
  });
  mousePad.addEventListener("pointermove", (event) => {
    if (!mouseGesture || mouseGesture.pointerId !== event.pointerId) return;
    const dx = event.clientX - mouseGesture.startX;
    const dy = event.clientY - mouseGesture.startY;
    if (!mouseGesture.moved && Math.hypot(dx, dy) < 8) return;
    mouseGesture.moved = true;
    const rect = mousePad.getBoundingClientRect();
    mouseGesture.dx = Math.max(-2, Math.min(2, dx / rect.width));
    mouseGesture.dy = Math.max(-2, Math.min(2, dy / rect.height));
  });
  mousePad.addEventListener("pointerup", async (event) => {
    if (!mouseGesture || mouseGesture.pointerId !== event.pointerId) return;
    const gesture = mouseGesture;
    mouseGesture = null;
    try {
      mousePad.releasePointerCapture(event.pointerId);
    } catch {}
    if (gesture.moved) {
      await runRemote("pointer", {
        action: "move_relative",
        dx: gesture.dx,
        dy: gesture.dy,
      });
    } else {
      await runRemote("pointer", { action: "left" });
    }
  });
  mousePad.addEventListener("pointercancel", () => {
    mouseGesture = null;
  });
  document.querySelector("#remote-right-click").addEventListener("click", () => {
    void runRemote("pointer", { action: "right" });
  });

  document.querySelector("#remote-screen-button").addEventListener("click", () => {
    void runRemote("screen_capture", {}, (result) => {
      document.querySelector("#remote-screen").src = `data:image/jpeg;base64,${result.image}`;
      document.querySelector("#remote-screen").hidden = false;
    });
  });

  document.querySelector("#remote-screen").addEventListener("click", (event) => {
    const image = event.currentTarget;
    const bounds = image.getBoundingClientRect();
    const x = Math.max(0, Math.min(1, (event.clientX - bounds.left) / bounds.width));
    const y = Math.max(0, Math.min(1, (event.clientY - bounds.top) / bounds.height));
    void runRemote("pointer", { action: "click", x, y });
  });

  document.querySelector("#remote-screen-fullscreen").addEventListener("click", async () => {
    const screen = document.querySelector("#remote-screen");
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await screen.requestFullscreen();
    } catch (error) {
      document.querySelector("#remote-message").textContent =
        `Schermo intero non disponibile: ${error.message}`;
    }
  });

  document.querySelector("#remote-wake-button").addEventListener("click", () => {
    void runRemote("wake", {});
  });
  document.querySelector("#remote-sleep-button").addEventListener("click", () => {
    void runRemote("sleep", {});
  });
  document.querySelector("#remote-volume-button").addEventListener("click", () => {
    void runRemote("volume", { action: "get" }, (result) => {
      document.querySelector("#remote-volume").value = result.level;
      document.querySelector("#remote-mute-button").textContent =
        result.muted ? "Togli muto" : "Muto";
      document.querySelector("#remote-message").textContent =
        `Volume PC: ${result.level}%${result.muted ? " (muto)" : ""}.`;
    });
  });
  document.querySelector("#remote-volume-set").addEventListener("click", () => {
    const level = Number(document.querySelector("#remote-volume").value);
    void runRemote("volume", { action: "set", level }, (result) => {
      document.querySelector("#remote-message").textContent = `Volume PC: ${result.level}%.`;
    });
  });
  document.querySelector("#remote-mute-button").addEventListener("click", (event) => {
    const muted = event.currentTarget.textContent === "Muto";
    void runRemote("volume", { action: muted ? "mute" : "unmute" }, (result) => {
      event.currentTarget.textContent = result.muted ? "Togli muto" : "Muto";
    });
  });
  document.querySelector("#remote-restart-button").addEventListener("click", () => {
    if (window.confirm("Confermi il riavvio del PC JARVIS?")) {
      void runRemote("power", { action: "restart", confirmed: true });
    }
  });
  document.querySelector("#remote-shutdown-button").addEventListener("click", () => {
    if (window.confirm("Confermi lo spegnimento del PC JARVIS?")) {
      void runRemote("power", { action: "shutdown", confirmed: true });
    }
  });
}
