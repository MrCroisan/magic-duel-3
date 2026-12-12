const TOKEN_KEY = "magic_duel_jwt";

export function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token) {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken() {
  localStorage.removeItem(TOKEN_KEY);
}

async function request(path, options = {}) {
  const token = getToken();
  const headers = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const response = await fetch(path, {
    ...options,
    headers,
  });

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    const detail = data?.detail;
    let message = "Ошибка соединения с сервером";
    if (typeof detail === "string") {
      message = detail;
    } else if (Array.isArray(detail) && detail.length > 0) {
      message = detail[0].msg || message;
    }
    throw new Error(message);
  }
  return data;
}

export function registerUser(username, password) {
  return request("/api/register", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
}

export function loginUser(username, password) {
  return request("/api/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
}

export function fetchMe() {
  return request("/api/me");
}

export function fetchLeaderboard() {
  return request("/api/leaderboard");
}

export function fetchMatchHistory() {
  return request("/api/matches/history");
}

export function fetchMatchLogs(matchId) {
  return request(`/api/matches/${matchId}/logs`);
}