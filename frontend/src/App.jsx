import React, { useEffect, useMemo, useRef, useState } from "react";
import { API_BASE, api, streamChat } from "./api";
const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const DIETS = ["veg", "jain", "eggetarian", "nonveg"];
const ALLERGENS = ["peanut", "dairy", "gluten", "soy", "tree_nut", "shellfish", "egg"];
const DEMO_ACCOUNTS = [
  { label: "Aarav · Veg, No Peanut (Bengaluru)", email: "veg@twiggy.test", password: "password123" },
  { label: "Diya · Jain, No Dairy (Mumbai)", email: "jain@twiggy.test", password: "password123" },
  { label: "Kabir · Non-Veg (Delhi)", email: "nonveg@twiggy.test", password: "password123" },
];
function getTimeGreeting() {
  const hr = new Date().getHours();
  if (hr < 11) return "Good morning! Craving a quick breakfast dosa or chai?";
  if (hr < 16) return "Good afternoon! Want a quick lunch under ₹300?";
  if (hr < 20) return "Good evening! Fancy spicy snacks or chaat?";
  return "Late-night hunger? Let's find fast open kitchens nearby!";
}
export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem("tg_token") || "");
  const [user, setUser] = useState(null);
  const [authMode, setAuthMode] = useState("login");
  const [authForm, setAuthForm] = useState({
    email: "",
    password: "",
    name: "",
    city: "Bengaluru",
    address: "Indiranagar 100ft Rd",
    diet: "veg",
    allergens: [],
    budget: 500,
  });
  const [authErr, setAuthErr] = useState("");
  const [sessionId, setSessionId] = useState(() => crypto.randomUUID());
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [cart, setCart] = useState({ items: [], total_amount: 0, item_count: 0, within_budget: true });
  const [orders, setOrders] = useState([]);
  const [editProfile, setEditProfile] = useState(false);
  const [profileDraft, setProfileDraft] = useState(null);
  const [listening, setListening] = useState(false);
  const [speakReplies, setSpeakReplies] = useState(false);
  const chatEndRef = useRef(null);
  const prevOrderStatusRef = useRef({});
  const timeSuggestion = useMemo(() => getTimeGreeting(), []);
  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streaming]);
  // Load user, cart, orders when token changes
  useEffect(() => {
    if (!token) return;
    localStorage.setItem("tg_token", token);
    (async () => {
      try {
        const [me, c, o] = await Promise.all([api.me(token), api.getCart(token), api.getOrders(token)]);
        setUser(me);
        setProfileDraft({ city: me.city, address: me.address, diet: me.diet, allergens: me.allergens || [], budget: me.budget });
        setCart(c);
        setOrders(o);
        const snap = {};
        o.forEach((x) => { snap[x.order_id] = x.status; });
        prevOrderStatusRef.current = snap;
        setMessages([
          {
            id: "welcome",
            role: "assistant",
            content: `${timeSuggestion}\nI'm Genie (MCP-powered). Your profile: ${me.diet.toUpperCase()} in ${me.city}, allergens blocked: ${me.allergens?.length ? me.allergens.join(", ") : "none"}, default budget ₹${me.budget}. What would you like to order?`,
            toolTrace: [],
          },
        ]);
      } catch {
        logout();
      }
    })();
  }, [token]);
  // G3: Live Order Status SSE Stream
  useEffect(() => {
    if (!token) return;
    const es = new EventSource(`${API_BASE}/api/orders/stream/live?token=${encodeURIComponent(token)}`);
    es.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        if (data.type === "orders" && Array.isArray(data.orders)) {
          setOrders(data.orders);
          data.orders.forEach((o) => {
            const prev = prevOrderStatusRef.current[o.order_id];
            if (prev && prev !== o.status) {
              setMessages((m) => [
                ...m,
                {
                  id: `status-${o.order_id}-${o.status}-${Date.now()}`,
                  role: "system",
                  content: `Live Order Update · ${o.order_id} (${o.restaurant_name}) is now ${o.status.replaceAll("_", " ")}!`,
                  toolTrace: [],
                },
              ]);
            }
            prevOrderStatusRef.current[o.order_id] = o.status;
          });
        }
      } catch {
        // ignore parse errors
      }
    };
    return () => es.close();
  }, [token]);
  function logout() {
    localStorage.removeItem("tg_token");
    setToken("");
    setUser(null);
    setMessages([]);
    setOrders([]);
  }
  async function handleDemoLogin(acc) {
    setAuthErr("");
    try {
      const res = await api.login(acc.email, acc.password);
      setSessionId(crypto.randomUUID());
      setToken(res.token);
    } catch (e) {
      setAuthErr(e.message);
    }
  }
  async function handleAuthSubmit(e) {
    e.preventDefault();
    setAuthErr("");
    try {
      const res = authMode === "login"
        ? await api.login(authForm.email, authForm.password)
        : await api.signup(authForm);
      setSessionId(crypto.randomUUID());
      setToken(res.token);
    } catch (err) {
      setAuthErr(err.message);
    }
  }
  async function sendMessage(textOverride) {
    const text = (textOverride ?? input).trim();
    if (!text || streaming) return;
    setInput("");
    setStreaming(true);
    const userMsg = { id: `u-${Date.now()}`, role: "user", content: text, toolTrace: [] };
    const assistantId = `a-${Date.now()}`;
    setMessages((prev) => [...prev, userMsg, { id: assistantId, role: "assistant", content: "", toolTrace: [] }]);
    try {
      await streamChat(token, text, sessionId, (ev) => {
        if (ev.type === "session" && ev.session_id) {
          setSessionId(ev.session_id);
        } else if (ev.type === "tool_call") {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId
                ? { ...m, toolTrace: [...m.toolTrace, { tool: ev.name, args: ev.args, result: null }] }
                : m
            )
          );
        } else if (ev.type === "tool_result") {
          setMessages((prev) =>
            prev.map((m) => {
              if (m.id !== assistantId) return m;
              const updated = [...m.toolTrace];
              const idx = updated.findIndex((t) => t.tool === ev.name && t.result === null);
              if (idx >= 0) updated[idx] = { ...updated[idx], result: ev.result };
              else updated.push({ tool: ev.name, args: {}, result: ev.result });
              return { ...m, toolTrace: updated };
            })
          );
        } else if (ev.type === "token") {
          setMessages((prev) =>
            prev.map((m) => (m.id === assistantId ? { ...m, content: m.content + ev.text } : m))
          );
        } else if (ev.type === "cart_update" && ev.cart) {
          setCart(ev.cart);
        } else if (ev.type === "done") {
          if (ev.cart) setCart(ev.cart);
          if (ev.orders) setOrders(ev.orders);
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId
                ? { ...m, content: ev.reply || m.content, toolTrace: ev.tool_trace || m.toolTrace }
                : m
            )
          );
          if (speakReplies && ev.reply && "speechSynthesis" in window) {
            window.speechSynthesis.cancel();
            window.speechSynthesis.speak(new SpeechSynthesisUtterance(ev.reply));
          }
        }
      });
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) => (m.id === assistantId ? { ...m, content: `Error: ${err.message}` } : m))
      );
    } finally {
      setStreaming(false);
    }
  }
  function startVoice() {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      alert("Voice input requires Chrome or Edge browser.");
      return;
    }
    const rec = new SpeechRec();
    rec.lang = "en-IN";
    rec.interimResults = false;
    setListening(true);
    rec.onresult = (e) => {
      const transcript = e.results[0][0].transcript;
      setInput(transcript);
      setListening(false);
      sendMessage(transcript);
    };
    rec.onerror = () => setListening(false);
    rec.onend = () => setListening(false);
    rec.start();
  }
  async function saveProfile(e) {
    e.preventDefault();
    const updated = await api.updateProfile(token, profileDraft);
    setUser(updated);
    setEditProfile(false);
    const freshCart = await api.getCart(token);
    setCart(freshCart);
  }
  async function adjustQty(dishId, qty) {
    const c = await api.updateCartItem(token, dishId, qty);
    setCart(c);
  }
  async function handleClearCart() {
    const c = await api.clearCart(token);
    setCart(c);
  }
  async function handleCancelOrder(orderId) {
    await api.cancelOrder(token, orderId);
    setOrders(await api.getOrders(token));
  }
  if (!token || !user) {
    return (
      <div>
        <div className="topbar">
          <div className="brand">Twiggy Genie <span className="badge">MCP + Gemini Agent</span></div>
        </div>
        <div className="auth-wrap">
          <h2 style={{ marginTop: 0 }}>Sign in to Twiggy Genie</h2>
          <p className="muted">1-Click Test Accounts (password: <code>password123</code>)</p>
          <div className="demo-grid">
            {DEMO_ACCOUNTS.map((acc) => (
              <button key={acc.email} className="btn" onClick={() => handleDemoLogin(acc)}>
                {acc.label}
              </button>
            ))}
          </div>
          <div className="row-gap" style={{ marginBottom: 14 }}>
            <button className={`btn btn-sm ${authMode === "login" ? "btn-primary" : ""}`} onClick={() => setAuthMode("login")}>Login</button>
            <button className={`btn btn-sm ${authMode === "signup" ? "btn-primary" : ""}`} onClick={() => setAuthMode("signup")}>Create Account</button>
          </div>
          <form onSubmit={handleAuthSubmit}>
            {authMode === "signup" && (
              <>
                <label>Name<input required value={authForm.name} onChange={(e) => setAuthForm({ ...authForm, name: e.target.value })} /></label>
                <label>City
                  <select value={authForm.city} onChange={(e) => setAuthForm({ ...authForm, city: e.target.value })}>
                    {CITIES.map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                </label>
                <label>Address<input value={authForm.address} onChange={(e) => setAuthForm({ ...authForm, address: e.target.value })} /></label>
                <label>Diet
                  <select value={authForm.diet} onChange={(e) => setAuthForm({ ...authForm, diet: e.target.value })}>
                    {DIETS.map((d) => <option key={d} value={d}>{d}</option>)}
                  </select>
                </label>
                <label>Default Budget (₹)<input type="number" min="50" value={authForm.budget} onChange={(e) => setAuthForm({ ...authForm, budget: Number(e.target.value) })} /></label>
              </>
            )}
            <label>Email<input type="email" required value={authForm.email} onChange={(e) => setAuthForm({ ...authForm, email: e.target.value })} /></label>
            <label>Password<input type="password" required value={authForm.password} onChange={(e) => setAuthForm({ ...authForm, password: e.target.value })} /></label>
            {authErr && <p style={{ color: "#fca5a5", fontSize: 12 }}>{authErr}</p>}
            <button className="btn btn-primary" style={{ width: "100%", marginTop: 6 }} type="submit">
              {authMode === "login" ? "Login" : "Sign Up & Start Ordering"}
            </button>
          </form>
        </div>
      </div>
    );
  }
  return (
    <div>
      <header className="topbar">
        <div className="brand">
          Twiggy Genie
          <span className="badge">MCP Streamable HTTP</span>
          <span className="muted">{user.name} · {user.city} · {user.diet.toUpperCase()}</span>
        </div>
        <div className="row-gap">
          <button className="btn btn-sm" onClick={() => setSpeakReplies((v) => !v)}>
            {speakReplies ? "Voice Reply: ON" : "Voice Reply: OFF"}
          </button>
          <button className="btn btn-sm" onClick={() => setEditProfile((v) => !v)}>
            {editProfile ? "Close Profile" : "Profile & Guardrails"}
          </button>
          <button className="btn btn-sm" onClick={() => { setSessionId(crypto.randomUUID()); setMessages([]); }}>
            New Chat
          </button>
          <button className="btn btn-sm btn-danger" onClick={logout}>Logout</button>
        </div>
      </header>
      <div className="layout">
        {/* LEFT: STREAMING CHAT + VISIBLE TOOL TRACE */}
        <section className="chat-col">
          <div className="chips">
            {[
              "Order something spicy under ₹300 that arrives in 30 minutes",
              "Make it two",
              "Yes, confirm and place the order",
              "Order from Spice House 7, whatever they recommend",
              "What was my usual last order?",
            ].map((q) => (
              <button key={q} className="chip" onClick={() => sendMessage(q)}>{q}</button>
            ))}
          </div>
          <div className="messages">
            {messages.map((m) => (
              <div key={m.id} className={`msg ${m.role}`}>
                {m.toolTrace?.length > 0 && (
                  <div style={{ marginBottom: 8 }}>
                    {m.toolTrace.map((t, idx) => (
                      <details key={idx} className="tool-box">
                        <summary>
                          MCP Tool: <code>{t.tool}</code> {t.result === null ? "(running...)" : t.result?.error ? "(blocked/error)" : "(ok)"}
                        </summary>
                        <pre className="tool-pre">
                          Args: {JSON.stringify(t.args, null, 2)}
                          {t.result ? `\n\nResult: ${JSON.stringify(t.result, null, 2)}` : ""}
                        </pre>
                      </details>
                    ))}
                  </div>
                )}
                <div>{m.content || (streaming && m.role === "assistant" ? "Thinking..." : "")}</div>
              </div>
            ))}
            <div ref={chatEndRef} />
          </div>
          <form className="composer" onSubmit={(e) => { e.preventDefault(); sendMessage(); }}>
            <button type="button" className="btn" onClick={startVoice} title="Voice Ordering (Web Speech API)">
              {listening ? "Listening..." : "Mic"}
            </button>
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder='Ask Genie e.g. "order something spicy under 300 in 30 mins"'
              disabled={streaming}
            />
            <button className="btn btn-primary" type="submit" disabled={streaming}>
              {streaming ? "Streaming..." : "Send"}
            </button>
          </form>
        </section>
        {/* RIGHT: LIVE CART + LIVE ORDERS + PROFILE */}
        <aside className="side-col">
          {editProfile && profileDraft && (
            <form className="card" onSubmit={saveProfile}>
              <h3>Safety Profile & Guardrails</h3>
              <label>City
                <select value={profileDraft.city} onChange={(e) => setProfileDraft({ ...profileDraft, city: e.target.value })}>
                  {CITIES.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
              </label>
              <label>Address<input value={profileDraft.address} onChange={(e) => setProfileDraft({ ...profileDraft, address: e.target.value })} /></label>
              <label>Diet
                <select value={profileDraft.diet} onChange={(e) => setProfileDraft({ ...profileDraft, diet: e.target.value })}>
                  {DIETS.map((d) => <option key={d} value={d}>{d}</option>)}
                </select>
              </label>
              <label>Default Budget (₹)<input type="number" min="50" value={profileDraft.budget} onChange={(e) => setProfileDraft({ ...profileDraft, budget: Number(e.target.value) })} /></label>
              <div style={{ marginBottom: 10 }}>
                <span className="muted">Blocked Allergens:</span>
                <div className="row-gap" style={{ marginTop: 6 }}>
                  {ALLERGENS.map((a) => {
                    const checked = profileDraft.allergens.includes(a);
                    return (
                      <button
                        type="button"
                        key={a}
                        className={`btn btn-sm ${checked ? "btn-primary" : ""}`}
                        onClick={() => {
                          const next = checked
                            ? profileDraft.allergens.filter((x) => x !== a)
                            : [...profileDraft.allergens, a];
                          setProfileDraft({ ...profileDraft, allergens: next });
                        }}
                      >
                        {a}
                      </button>
                    );
                  })}
                </div>
              </div>
              <button className="btn btn-primary" type="submit" style={{ width: "100%" }}>Save Profile</button>
            </form>
          )}
          {/* LIVE CART PANEL */}
          <div className="card">
            <h3>
              <span>Live Cart ({cart.item_count || 0})</span>
              {cart.items?.length > 0 && (
                <button className="btn btn-sm btn-danger" onClick={handleClearCart}>Clear</button>
              )}
            </h3>
            {!cart.items?.length ? (
              <p className="muted">Cart is empty. Ask Genie to search and add dishes!</p>
            ) : (
              <>
                <div className="muted" style={{ marginBottom: 8 }}>
                  <strong>{cart.restaurant?.name}</strong> · ETA ~{cart.estimated_eta_minutes} mins
                </div>
                {cart.items.map((it) => (
                  <div key={it.dish_id} className="cart-row">
                    <div>
                      <div><strong>{it.name}</strong></div>
                      <div className="muted">₹{it.unit_price} · Spice {it.spice_level}/5 · {it.veg_type}</div>
                    </div>
                    <div className="row-gap">
                      <button className="btn btn-sm" onClick={() => adjustQty(it.dish_id, it.quantity - 1)}>-</button>
                      <span>{it.quantity}</span>
                      <button className="btn btn-sm" onClick={() => adjustQty(it.dish_id, it.quantity + 1)}>+</button>
                      <strong>₹{it.line_total}</strong>
                    </div>
                  </div>
                ))}
                <div style={{ marginTop: 10, display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <span>
                    Total: <strong>₹{cart.total_amount}</strong>{" "}
                    <span className="muted">(Budget ₹{cart.budget})</span>
                  </span>
                  <button className="btn btn-sm btn-primary" onClick={() => sendMessage("Preview my order so I can confirm")}>
                    Preview & Confirm
                  </button>
                </div>
                {!cart.within_budget && (
                  <p style={{ color: "#fca5a5", fontSize: 12, margin: "6px 0 0" }}>
                    Warning: exceeds your ₹{cart.budget} default budget.
                  </p>
                )}
              </>
            )}
          </div>
          {/* LIVE ORDERS PANEL */}
          <div className="card">
            <h3>
              <span>Live Orders ({orders.length})</span>
              <span className="muted">Auto-updates live</span>
            </h3>
            {!orders.length ? (
              <p className="muted">No orders yet.</p>
            ) : (
              orders.slice(0, 6).map((o) => (
                <div key={o.order_id} style={{ padding: "10px 0", borderBottom: "1px solid #232834" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                    <strong>{o.restaurant_name}</strong>
                    <span className={`order-pill ${o.status}`}>{o.status}</span>
                  </div>
                  <div className="muted" style={{ marginTop: 4 }}>
                    {o.order_id} · ₹{o.total_amount} · ETA {o.estimated_eta_minutes}m
                  </div>
                  <div className="muted" style={{ marginTop: 2 }}>
                    {o.items?.map((i) => `${i.quantity}x ${i.name}`).join(", ")}
                  </div>
                  {["PLACED", "ACCEPTED", "PREPARING"].includes(o.status) && (
                    <button
                      className="btn btn-sm btn-danger"
                      style={{ marginTop: 6 }}
                      onClick={() => handleCancelOrder(o.order_id)}
                    >
                      Cancel Order
                    </button>
                  )}
                </div>
              ))
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}