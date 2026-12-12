import { MANA_DROP_ICON, getSpellIconSvg } from "./spells-icons.js";

const MAX_HP_SEGMENTS = 20;
const MAX_MP_SEGMENTS = 10;

const SPELL_TYPE_LABELS = {
  damage: "УРОН",
  heal: "ЛЕЧЕНИЕ",
  mana: "МАНА",
};

export function switchScreen(screenId) {
  document.querySelectorAll(".screen").forEach((el) => {
    el.classList.toggle("active", el.id === screenId);
  });
}

export function showToast(message, variant = "error") {
  const container = document.getElementById("toast-container");
  const toast = document.createElement("div");
  toast.className = `toast ${variant === "info" ? "info" : ""}`;
  toast.textContent = message;
  container.appendChild(toast);
  window.setTimeout(() => {
    toast.remove();
  }, 3200);
}

export function cloneMagePortrait(isP1 = true) {
  const tplId = isP1 ? "svg-mage-dark" : "svg-mage-fire";
  const tpl = document.getElementById(tplId);
  const clone = tpl.cloneNode(true);
  clone.removeAttribute("id");
  return clone;
}

export function renderLobbyProfile(user) {
  document.getElementById("lobby-username").textContent = user.username;
  document.getElementById("lobby-rating").textContent = user.rating;
  document.getElementById("lobby-wins").textContent = user.wins;
  document.getElementById("lobby-losses").textContent = user.losses;

  const avatarSlot = document.getElementById("lobby-avatar-slot");
  avatarSlot.replaceChildren(cloneMagePortrait(true));

  const showcase = document.getElementById("lobby-showcase-mage");
  showcase.replaceChildren(cloneMagePortrait(true));
}

export function setWsStatus(online) {
  const badge = document.getElementById("ws-status-badge");
  badge.textContent = online ? "WS: В СЕТИ" : "WS: ОФЛАЙН";
  badge.classList.toggle("online", online);
}

export function renderLeaderboard(entries, currentUserId) {
  const tbody = document.getElementById("leaderboard-body");
  tbody.innerHTML = "";

  if (!entries || entries.length === 0) {
    tbody.innerHTML = `<tr><td colspan="4" class="dim-text">Список магов пуст</td></tr>`;
    return;
  }

  const medals = { 1: "🥇", 2: "🥈", 3: "🥉" };

  entries.forEach((entry) => {
    const tr = document.createElement("tr");
    if (entry.id === currentUserId) {
      tr.classList.add("is-me");
    }
    const rankIcon = medals[entry.rank] || `${entry.rank}.`;
    tr.innerHTML = `
      <td>${rankIcon}</td>
      <td>${escapeHtml(entry.username)}</td>
      <td class="gold-text">${entry.rating}</td>
      <td>${entry.wins}/${entry.losses}</td>
    `;
    tbody.appendChild(tr);
  });
}

export function renderMatchHistory(entries, onOpenLog) {
  const tbody = document.getElementById("history-body");
  tbody.innerHTML = "";

  if (!entries || entries.length === 0) {
    tbody.innerHTML = `<tr><td colspan="4" class="dim-text">Боёв пока нет</td></tr>`;
    return;
  }

  entries.forEach((entry) => {
    const tr = document.createElement("tr");
    const statusLabel = entry.is_winner
      ? `<span class="heal-text">ПОБЕДА</span>`
      : `<span class="blood-text">ПОРАЖ.</span>`;

    const tdOutcome = document.createElement("td");
    tdOutcome.innerHTML = statusLabel;

    const tdOpp = document.createElement("td");
    tdOpp.textContent = entry.opponent_username;

    const tdTurns = document.createElement("td");
    tdTurns.textContent = `${entry.turns_count}`;

    const tdBtn = document.createElement("td");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "ps1-btn btn-mini";
    btn.textContent = "ЛОГ";
    btn.addEventListener("click", () => onOpenLog(entry));
    tdBtn.appendChild(btn);

    tr.append(tdOutcome, tdOpp, tdTurns, tdBtn);
    tbody.appendChild(tr);
  });
}

export function initArenaBars() {
  ["player-hp-bar", "opponent-hp-bar"].forEach((id) => {
    const el = document.getElementById(id);
    if (el.children.length === MAX_HP_SEGMENTS) return;
    el.innerHTML = "";
    for (let i = 0; i < MAX_HP_SEGMENTS; i += 1) {
      const seg = document.createElement("div");
      seg.className = "bar-segment filled";
      el.appendChild(seg);
    }
  });

  ["player-mp-bar", "opponent-mp-bar"].forEach((id) => {
    const el = document.getElementById(id);
    if (el.children.length === MAX_MP_SEGMENTS) return;
    el.innerHTML = "";
    for (let i = 0; i < MAX_MP_SEGMENTS; i += 1) {
      const seg = document.createElement("div");
      seg.className = "bar-segment filled";
      el.appendChild(seg);
    }
  });
}

function updateSegmentedBar(barId, current, max, segmentsCount) {
  const bar = document.getElementById(barId);
  const filledSegments = Math.max(
    0,
    Math.min(segmentsCount, Math.ceil((current / max) * segmentsCount))
  );
  Array.from(bar.children).forEach((seg, index) => {
    seg.classList.toggle("filled", index < filledSegments);
  });
}

export function renderArenaState(state, previousTurnPlayerId, onPlayCard) {
  initArenaBars();

  const { you, opponent, is_your_turn, turn_number } = state;

  document.getElementById("player-name").textContent = you.username;
  document.getElementById("player-rating").textContent = you.rating;
  document.getElementById("player-hp-text").textContent = `${you.hp} / 100`;
  document.getElementById("player-mp-text").textContent = `${you.mp} / 10`;

  document.getElementById("opponent-name").textContent = opponent.username;
  document.getElementById("opponent-rating").textContent = opponent.rating;
  document.getElementById("opponent-hp-text").textContent = `${opponent.hp} / 100`;
  document.getElementById("opponent-mp-text").textContent = `${opponent.mp} / 10`;

  const pAvatar = document.getElementById("player-avatar");
  if (!pAvatar.dataset.renderedRole || pAvatar.dataset.renderedRole !== String(you.is_p1)) {
    pAvatar.replaceChildren(cloneMagePortrait(you.is_p1));
    pAvatar.dataset.renderedRole = String(you.is_p1);
  }

  const oAvatar = document.getElementById("opponent-avatar");
  if (!oAvatar.dataset.renderedRole || oAvatar.dataset.renderedRole !== String(opponent.is_p1)) {
    oAvatar.replaceChildren(cloneMagePortrait(opponent.is_p1));
    oAvatar.dataset.renderedRole = String(opponent.is_p1);
  }

  updateSegmentedBar("player-hp-bar", you.hp, 100, MAX_HP_SEGMENTS);
  updateSegmentedBar("player-mp-bar", you.mp, 10, MAX_MP_SEGMENTS);
  updateSegmentedBar("opponent-hp-bar", opponent.hp, 100, MAX_HP_SEGMENTS);
  updateSegmentedBar("opponent-mp-bar", opponent.mp, 10, MAX_MP_SEGMENTS);

  const oppHand = document.getElementById("opponent-hand-backs");
  oppHand.innerHTML = "";
  for (let i = 0; i < opponent.hand_count; i += 1) {
    const back = document.createElement("div");
    back.className = "card-back ps1-bevel";
    back.innerHTML = "<span>?</span>";
    oppHand.appendChild(back);
  }

  const playerPanel = document.getElementById("player-panel");
  const opponentPanel = document.getElementById("opponent-panel");
  playerPanel.classList.toggle("active-turn", is_your_turn);
  opponentPanel.classList.toggle("active-turn", !is_your_turn);

  const banner = document.getElementById("turn-banner");
  banner.textContent = is_your_turn ? "ВАШ ХОД" : "ХОД СОПЕРНИКА";
  banner.classList.toggle("your-turn", is_your_turn);
  banner.classList.toggle("enemy-turn", !is_your_turn);

  if (previousTurnPlayerId !== state.current_turn_player_id) {
    banner.classList.remove("turn-flash");
    void banner.offsetWidth;
    banner.classList.add("turn-flash");
  }

  document.getElementById("turn-counter-label").textContent = `ХОД #${turn_number}`;

  const handEl = document.getElementById("player-hand");
  handEl.innerHTML = "";
  let actionLocked = false;

  you.hand.forEach((spell) => {
    const canAfford = you.mp >= spell.mana_cost;
    const isUsable = is_your_turn && canAfford;

    const card = document.createElement("button");
    card.type = "button";
    card.className = `spell-card ${isUsable ? "" : "disabled"}`;
    card.disabled = !isUsable;

    card.innerHTML = `
      <div class="card-header">
        <span class="card-name">${escapeHtml(spell.name)}</span>
        <span class="card-mana-badge">${MANA_DROP_ICON}${spell.mana_cost}</span>
      </div>
      <div class="card-icon-frame">
        ${getSpellIconSvg(spell.icon_code)}
      </div>
      <div class="card-desc">${escapeHtml(spell.description)}</div>
      <div class="card-type-footer">${SPELL_TYPE_LABELS[spell.type] || "МАГИЯ"}</div>
    `;

    card.addEventListener("click", () => {
      if (!isUsable || actionLocked) return;
      actionLocked = true;
      handEl.querySelectorAll(".spell-card").forEach((c) => {
        c.disabled = true;
      });
      card.classList.remove("card-slam");
      void card.offsetWidth;
      card.classList.add("card-slam");
      window.setTimeout(() => onPlayCard(spell.id), 140);
    });

    handEl.appendChild(card);
  });

  document.getElementById("btn-skip-turn").disabled = !is_your_turn;
}

export function updateTurnTimerBar(secondsLeft, totalSeconds) {
  const fill = document.getElementById("turn-timer-fill");
  const label = document.getElementById("turn-timer-seconds");

  const pct = Math.max(0, Math.min(100, (secondsLeft / totalSeconds) * 100));
  fill.style.width = `${pct}%`;
  label.textContent = `${Math.max(0, Math.ceil(secondsLeft))}с`;

  const urgent = secondsLeft < 10;
  fill.classList.toggle("urgent", urgent);
  label.classList.toggle("urgent", urgent);
}

export function spawnFloatingText(isPlayerTarget, text, cssClass) {
  const layerId = isPlayerTarget ? "player-float-layer" : "opponent-float-layer";
  const layer = document.getElementById(layerId);
  const el = document.createElement("div");
  el.className = `floating-number ${cssClass}`;
  el.textContent = text;
  layer.appendChild(el);
  window.setTimeout(() => el.remove(), 820);
}

export function triggerTurnEffects(logEntry, currentUserId) {
  const actorIsYou = logEntry.player_id === currentUserId;
  const targetIsYou = logEntry.target_id === currentUserId;

  if (logEntry.damage_dealt > 0) {
    const victimAvatar = document.getElementById(
      targetIsYou ? "player-avatar" : "opponent-avatar"
    );
    victimAvatar.classList.remove("shake");
    void victimAvatar.offsetWidth;
    victimAvatar.classList.add("shake");

    const flash = document.getElementById("screen-flash");
    flash.classList.remove("active");
    void flash.offsetWidth;
    flash.classList.add("active");

    spawnFloatingText(targetIsYou, `-${logEntry.damage_dealt}`, "dmg");
    if (logEntry.is_crit) {
      spawnFloatingText(targetIsYou, "КРИТ!", "crit");
    }
  }

  if (logEntry.heal_done > 0) {
    const casterAvatar = document.getElementById(
      actorIsYou ? "player-avatar" : "opponent-avatar"
    );
    casterAvatar.classList.remove("heal-pulse");
    void casterAvatar.offsetWidth;
    casterAvatar.classList.add("heal-pulse");

    spawnFloatingText(actorIsYou, `+${logEntry.heal_done}`, "heal");
  }

  if (logEntry.mana_restored > 0) {
    const mpBar = document.getElementById(
      actorIsYou ? "player-mp-bar" : "opponent-mp-bar"
    );
    mpBar.classList.remove("mana-pulse");
    void mpBar.offsetWidth;
    mpBar.classList.add("mana-pulse");
    window.setTimeout(() => mpBar.classList.remove("mana-pulse"), 600);

    spawnFloatingText(actorIsYou, `+${logEntry.mana_restored} MP`, "mana");
  }
}

export function appendArenaLogEntry(logEntry, animationType) {
  const container = document.getElementById("arena-combat-log");
  const line = document.createElement("div");

  let typeClass = "type-damage";
  if (animationType === "crit") typeClass = "type-crit";
  else if (animationType === "heal") typeClass = "type-heal";
  else if (animationType === "mana") typeClass = "type-mana";

  line.className = `log-line ${typeClass}`;
  line.innerHTML = `
    <span class="log-turn-tag">[Х${logEntry.turn_number}]</span>
    <span>${escapeHtml(logEntry.log_text)}</span>
    <span class="log-hp-tag">HP: P1 ${logEntry.p1_hp_after} | P2 ${logEntry.p2_hp_after}</span>
  `;
  container.appendChild(line);
  container.scrollTop = container.scrollHeight;
}

export function clearArenaLog() {
  document.getElementById("arena-combat-log").innerHTML = "";
}

export function showGameOverModal(isWinner, ratingInfo, reasonSubtitle) {
  const modal = document.getElementById("modal-gameover");
  const title = document.getElementById("gameover-title");
  const sub = document.getElementById("gameover-subtitle");
  const ratingEl = document.getElementById("gameover-rating");

  title.textContent = isWinner ? "ПОБЕДА!" : "ПОРАЖЕНИЕ";
  title.className = `gameover-title ${isWinner ? "victory" : "defeat"}`;

  sub.textContent =
    reasonSubtitle ||
    (isWinner ? "Магия соперника развеяна в прах!" : "Ваша цитадель пала...");

  if (ratingInfo) {
    const sign = ratingInfo.delta >= 0 ? "+" : "";
    ratingEl.textContent = `${ratingInfo.old} → ${ratingInfo.new} (${sign}${ratingInfo.delta})`;
  } else {
    ratingEl.textContent = "Рейтинг обновлён";
  }

  modal.hidden = false;
}

export function hideGameOverModal() {
  document.getElementById("modal-gameover").hidden = true;
}

export function showMatchLogModal(matchSummary, logs) {
  const modal = document.getElementById("modal-matchlog");
  const title = document.getElementById("matchlog-title");
  const content = document.getElementById("matchlog-content");

  title.textContent = `ЛОГ БОЯ #${matchSummary.id} vs ${matchSummary.opponent_username}`;
  content.innerHTML = "";

  if (!logs || logs.length === 0) {
    content.innerHTML = `<div class="dim-text">Записи ходов отсутствуют.</div>`;
  } else {
    logs.forEach((item) => {
      const row = document.createElement("div");
      const text = item.log_text || "";
      let typeClass = "type-damage";
      if (text.includes("КРИТ")) typeClass = "type-crit";
      else if (text.includes("MP") && !text.includes("урона")) typeClass = "type-mana";
      else if (text.includes("+") && text.includes("HP") && !text.includes("урона")) {
        typeClass = "type-heal";
      }

      row.className = `log-line ${typeClass}`;
      row.innerHTML = `
        <span class="log-turn-tag">Ход ${item.turn_number} |</span>
        <span>${escapeHtml(item.log_text)}</span>
        <span class="log-hp-tag">HP после хода: ${item.p1_hp_after} / ${item.p2_hp_after} | MP: ${item.p1_mp_after} / ${item.p2_mp_after}</span>
      `;
      content.appendChild(row);
    });
  }

  modal.hidden = false;
}

export function hideMatchLogModal() {
  document.getElementById("modal-matchlog").hidden = true;
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}