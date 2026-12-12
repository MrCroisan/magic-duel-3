import * as api from "./api.js";
import { GameWebSocket } from "./ws.js";
import * as ui from "./ui.js";

const state = {
  authMode: "login",
  user: null,
  ws: null,
  searching: false,
  searchSeconds: 0,
  searchTimerId: null,
  turnTimerId: null,
  turnSecondsLeft: 30,
  turnTimeoutTotal: 30,
  currentMatchId: null,
  previousTurnPlayerId: null,
  opponentDisconnected: false,
};

function initAuthHandlers() {
  const tabLogin = document.getElementById("tab-login");
  const tabRegister = document.getElementById("tab-register");
  const submitBtn = document.getElementById("auth-submit-btn");
  const form = document.getElementById("auth-form");
  const errorBox = document.getElementById("auth-error");
  const authPanel = document.querySelector(".auth-panel");

  function setMode(mode) {
    state.authMode = mode;
    tabLogin.classList.toggle("active", mode === "login");
    tabRegister.classList.toggle("active", mode === "register");
    submitBtn.textContent =
      mode === "login" ? "ВОЙТИ В БАШНЮ" : "СОЗДАТЬ МАГА";
    errorBox.hidden = true;
  }

  tabLogin.addEventListener("click", () => setMode("login"));
  tabRegister.addEventListener("click", () => setMode("register"));

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    errorBox.hidden = true;

    const username = document.getElementById("auth-username").value.trim();
    const password = document.getElementById("auth-password").value;

    submitBtn.disabled = true;
    try {
      const fn = state.authMode === "login" ? api.loginUser : api.registerUser;
      const res = await fn(username, password);
      api.setToken(res.token);
      state.user = res.user;
      await enterLobby();
    } catch (err) {
      errorBox.textContent = err.message;
      errorBox.hidden = false;
      authPanel.classList.remove("form-shake");
      void authPanel.offsetWidth;
      authPanel.classList.add("form-shake");
    } finally {
      submitBtn.disabled = false;
    }
  });
}

function initLobbyHandlers() {
  document.getElementById("btn-logout").addEventListener("click", () => {
    stopSearchTimer();
    stopTurnTimer();
    if (state.ws) state.ws.disconnect();
    api.clearToken();
    state.user = null;
    ui.switchScreen("screen-auth");
  });

  document.getElementById("btn-find-match").addEventListener("click", () => {
    if (!state.ws || !state.ws.send({ type: "join_queue" })) {
      ui.showToast("WebSocket ещё не подключён. Повторите через секунду.");
    }
  });

  document.getElementById("btn-play-bot").addEventListener("click", () => {
    if (!state.ws || !state.ws.send({ type: "start_bot_match" })) {
      ui.showToast("WebSocket ещё не подключён. Повторите через секунду.");
    }
  });

  document.getElementById("btn-cancel-search").addEventListener("click", () => {
    if (state.ws) {
      state.ws.send({ type: "leave_queue" });
    }
    stopSearchTimer();
  });
}

function initArenaAndModalHandlers() {
  document.getElementById("btn-skip-turn").addEventListener("click", () => {
    if (state.ws) {
      state.ws.send({ type: "skip_turn" });
    }
  });

  document.getElementById("btn-return-lobby").addEventListener("click", async () => {
    ui.hideGameOverModal();
    stopTurnTimer();
    state.currentMatchId = null;
    state.previousTurnPlayerId = null;
    state.opponentDisconnected = false;
    await refreshLobbyData();
    ui.switchScreen("screen-lobby");
  });

  document.getElementById("btn-close-matchlog").addEventListener("click", ui.hideMatchLogModal);
  document.getElementById("btn-close-matchlog-bottom").addEventListener("click", ui.hideMatchLogModal);

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      ui.hideMatchLogModal();
    }
  });
}

function startSearchTimer() {
  stopSearchTimer();
  state.searching = true;
  state.searchSeconds = 0;

  document.getElementById("btn-find-match").hidden = true;
  document.getElementById("btn-play-bot").hidden = true;
  document.getElementById("searching-box").hidden = false;
  updateSearchLabel();

  state.searchTimerId = window.setInterval(() => {
    state.searchSeconds += 1;
    updateSearchLabel();
  }, 1000);
}

function stopSearchTimer() {
  state.searching = false;
  if (state.searchTimerId !== null) {
    window.clearInterval(state.searchTimerId);
    state.searchTimerId = null;
  }
  document.getElementById("btn-find-match").hidden = false;
  document.getElementById("btn-play-bot").hidden = false;
  document.getElementById("searching-box").hidden = true;
}

function updateSearchLabel() {
  const mins = Math.floor(state.searchSeconds / 60);
  const secs = String(state.searchSeconds % 60).padStart(2, "0");
  document.getElementById("searching-timer").textContent = `ПОИСК... (${mins}:${secs})`;
}

function startTurnTimer(secondsLeft, totalSeconds) {
  stopTurnTimer();
  state.turnSecondsLeft = secondsLeft;
  state.turnTimeoutTotal = totalSeconds;
  ui.updateTurnTimerBar(state.turnSecondsLeft, state.turnTimeoutTotal);

  state.turnTimerId = window.setInterval(() => {
    state.turnSecondsLeft = Math.max(0, state.turnSecondsLeft - 0.25);
    ui.updateTurnTimerBar(state.turnSecondsLeft, state.turnTimeoutTotal);
    if (state.turnSecondsLeft <= 0) {
      stopTurnTimer();
    }
  }, 250);
}

function stopTurnTimer() {
  if (state.turnTimerId !== null) {
    window.clearInterval(state.turnTimerId);
    state.turnTimerId = null;
  }
}

async function refreshLobbyData() {
  try {
    const [me, leaderboard, history] = await Promise.all([
      api.fetchMe(),
      api.fetchLeaderboard(),
      api.fetchMatchHistory(),
    ]);
    state.user = me;
    ui.renderLobbyProfile(me);
    ui.renderLeaderboard(leaderboard, me.id);
    ui.renderMatchHistory(history, handleOpenMatchLog);
  } catch (err) {
    ui.showToast(err.message);
  }
}

async function handleOpenMatchLog(matchEntry) {
  try {
    const logs = await api.fetchMatchLogs(matchEntry.id);
    ui.showMatchLogModal(matchEntry, logs);
  } catch (err) {
    ui.showToast(err.message);
  }
}

function connectWebSocket() {
  const token = api.getToken();
  if (!token) return;

  if (state.ws) {
    state.ws.disconnect();
  }

  state.ws = new GameWebSocket({
    onOpen: () => {
      ui.setWsStatus(true);
    },
    onClose: (_event, manual) => {
      ui.setWsStatus(false);
      stopSearchTimer();
      if (!manual && api.getToken()) {
        window.setTimeout(() => {
          if (api.getToken()) connectWebSocket();
        }, 2000);
      }
    },
    onMessage: handleServerMessage,
  });
  state.ws.connect(token);
}

function handleServerMessage(msg) {
  switch (msg.type) {
    case "pong":
      break;

    case "queue_joined":
      startSearchTimer();
      break;

    case "queue_left":
      stopSearchTimer();
      break;

    case "match_found":
      stopSearchTimer();
      state.opponentDisconnected = false;
      state.previousTurnPlayerId = null;
      if (state.currentMatchId !== msg.match_id) {
        state.currentMatchId = msg.match_id;
        ui.clearArenaLog();
      }
      ui.hideGameOverModal();
      ui.switchScreen("screen-arena");
      ui.showToast(`Бой начинается: против ${msg.opponent.username}!`, "info");
      break;

    case "game_state": {
      const gs = msg.state;
      if (state.currentMatchId !== gs.match_id) {
        state.currentMatchId = gs.match_id;
        ui.clearArenaLog();
        if (Array.isArray(gs.recent_logs)) {
          gs.recent_logs.forEach((item) => {
            ui.appendArenaLogEntry(item, item.log_text.includes("КРИТ") ? "crit" : "damage");
          });
        }
      }
      ui.switchScreen("screen-arena");
      ui.renderArenaState(gs, state.previousTurnPlayerId, (spellId) => {
        if (state.ws) {
          state.ws.send({ type: "play_card", spell_id: spellId });
        }
      });
      state.previousTurnPlayerId = gs.current_turn_player_id;
      startTurnTimer(gs.turn_seconds_left, gs.turn_timeout_total || 30);
      break;
    }

    case "turn_result":
      ui.triggerTurnEffects(msg.log_entry, state.user.id);
      ui.appendArenaLogEntry(msg.log_entry, msg.animation);
      break;

    case "opponent_disconnected":
      state.opponentDisconnected = true;
      ui.showToast("Соперник покинул арену! Победа присуждается вам.", "info");
      break;

    case "game_over": {
      stopTurnTimer();
      const isWinner = msg.winner_id === state.user.id;
      const myChange = msg.rating_change?.[String(state.user.id)];
      const reason = state.opponentDisconnected
        ? "Соперник сбежал с поля боя — техническая победа!"
        : null;
      ui.showGameOverModal(isWinner, myChange, reason);
      break;
    }

    case "error":
      ui.showToast(msg.message);
      break;

    default:
      break;
  }
}

async function enterLobby() {
  await refreshLobbyData();
  ui.switchScreen("screen-lobby");
  connectWebSocket();
}

async function bootstrap() {
  initAuthHandlers();
  initLobbyHandlers();
  initArenaAndModalHandlers();

  const token = api.getToken();
  if (!token) {
    ui.switchScreen("screen-auth");
    return;
  }

  try {
    state.user = await api.fetchMe();
    await enterLobby();
  } catch {
    api.clearToken();
    ui.switchScreen("screen-auth");
  }
}

document.addEventListener("DOMContentLoaded", bootstrap);