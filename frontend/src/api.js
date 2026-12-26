export const API_BASE = (import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");
async function req(path, { method = "GET", token, body } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg = data?.detail?.message || data?.detail || data?.error || `HTTP ${res.status}`;
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return data;
}
export const api = {
  login: (email, password) => req("/api/auth/login", { method: "POST", body: { email, password } }),
  signup: (payload) => req("/api/auth/signup", { method: "POST", body: payload }),
  me: (token) => req("/api/auth/me", { token }),
  updateProfile: (token, payload) => req("/api/auth/profile", { method: "PUT", token, body: payload }),
  getCart: (token) => req("/api/cart", { token }),
  updateCartItem: (token, dishId, quantity) => req(`/api/cart/items/${dishId}`, { method: "PUT", token, body: { quantity } }),
  clearCart: (token) => req("/api/cart", { method: "DELETE", token }),
  getOrders: (token) => req("/api/orders", { token }),
  cancelOrder: (token, orderId) => req(`/api/orders/${orderId}/cancel`, { method: "POST", token }),
  restaurants: (token, query = "") => req(`/api/restaurants?limit=20${query ? `&query=${encodeURIComponent(query)}` : ""}`, { token }),
};
export async function streamChat(token, message, sessionId, onEvent) {
  const res = await fetch(`${API_BASE}/api/chat/stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({ message, session_id: sessionId }),
  });
  if (!res.ok || !res.body) {
    throw new Error(`Chat stream failed (${res.status})`);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() || "";
    for (const part of parts) {
      const line = part.split("\n").find((l) => l.startsWith("data: "));
      if (!line) continue;
      try {
        const ev = JSON.parse(line.slice(6));
        onEvent(ev);
      } catch {
        // ignore partial line
      }
    }
  }
}