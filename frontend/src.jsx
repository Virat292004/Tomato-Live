import React, { useState, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  Bike,
  Store,
  UserRound,
  ChartNoAxesCombined,
  ArrowRight,
  Check,
  Clock3,
  MessageCircle,
  History,
  ArrowLeft,
  ExternalLink,
  Radio,
  Send,
  ShoppingBag,
} from "lucide-react";
import "@fontsource-variable/dm-sans";
import "@fontsource/dm-serif-display";
import {
  api,
  start,
  ensureShops,
  kitchen,
  restaurantName,
  useTracking,
  terminal,
  dest,
  state,
  time,
  money,
  short,
} from "./client";
import Storefront from "./Storefront";
import TripMap from "./Map";
import "./style.css";

const hosted = import.meta.env.VITE_RENDER_DEMO === "true";
const roles = [
  ["Customer", UserRound],
  ["Restaurant", Store],
  ["Rider", Bike],
  ["Admin", ChartNoAxesCombined],
];
function App() {
  const [role, choose] = useState(0),
    [tab, show] = useState("Menu"),
    [session, save] = useState(() =>
      JSON.parse(sessionStorage.session || "null"),
    );
  const [orders, list] = useState([]),
    [focus, select] = useState(null),
    [busy, lock] = useState(false),
    [error, warn] = useState(""),
    [network, offline] = useState(""),
    [offers, update] = useState([]),
    [online, presence] = useState(false),
    [timeline, events] = useState([]),
    [attempts, dispatch] = useState([]);
  const [drive, move] = useState(() =>
      JSON.parse(sessionStorage.drive || "null"),
    ),
    [gps, fix] = useState(null),
    [refresh, reload] = useState(0);
  const [loading, wait] = useState(!!session);
  const active = orders.find((o) => !terminal(o)),
    o = orders.find((i) => i.id === focus) || active || orders[0];
  const snap = useTracking(active, session?.customer);
  const loc = snap?.location || gps;
  const arrived = drive?.id === active?.id && drive?.done;
  const refreshNow = () => reload((i) => i + 1);
  const rider = session && "riders/" + session.rider.id;
  function go(n) {
    if (n === 0 && !active) window.location.hash = "/";
    choose(n);
    warn("");
    select(null);
    show(active ? "Order" : "Menu");
    window.scrollTo(0, 0);
  }
  async function act(fn) {
    if (busy) return;
    lock(true);
    warn("");
    try {
      await fn();
      refreshNow();
    } catch (e) {
      warn(e.message);
    } finally {
      lock(false);
    }
  }
  useEffect(() => {
    if (!session) return;
    let live = true,
      timer;
    async function poll() {
      try {
        const data = await api("orders", session.customer);
        const availability = await api(rider + "/availability", session.rider);
        if (!live) return;
        list(data);
        presence(availability.online);
        update(availability.offers);
        offline("");
        wait(false);
      } catch (e) {
        if (live) {
          offline(
            e.status === 401 ? "Session expired. Start a new demo." : e.message,
          );
          wait(false);
        }
      }
      if (live)
        timer = setTimeout(poll, active?.status === "READY" ? 1000 : 3000);
    }
    poll();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [session, refresh, active?.status]);
  useEffect(() => {
    if (!o) return;
    let live = true;
    events([]);
    dispatch([]);
    Promise.all([
      api("orders/" + o.id + "/timeline", session.customer),
      api("orders/" + o.id + "/dispatch", kitchen(session, o)),
    ])
      .then(([t, d]) => {
        if (live) {
          events(t);
          dispatch(d);
        }
      })
      .catch((e) => {
        if (live) warn(e.message);
      });
    return () => {
      live = false;
    };
  }, [o?.id, o?.status, o?.rider_id, offers[0]?.offer_id, refresh]);
  useEffect(() => {
    if (!active || !session) return;
    let live = true,
      timer;
    async function send() {
      const moving = drive?.id === active.id && active.status === "PICKED_UP";
      const t = moving ? Math.min(1, (Date.now() - drive.start) / 40000) : 0;
      const p = session.fixes?.[Math.floor(t * 40)] || {
        lat: session.near.lat + (dest.lat - session.near.lat) * t,
        lng: session.near.lng + (dest.lng - session.near.lng) * t,
      };
      try {
        await api(rider + "/location", session.rider, p);
        if (live) {
          fix(p);
          if (t === 1 && !drive.done) {
            const next = { ...drive, done: true };
            sessionStorage.drive = JSON.stringify(next);
            move(next);
          }
        }
      } catch (e) {
        if (live) warn(e.message);
      }
      if (live) timer = setTimeout(send, moving && t < 1 ? 1000 : 12000);
    }
    send();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [active?.id, active?.status, drive, session]);
  function place(items, total, index, cartKey) {
    act(async () => {
      const s = session ? await ensureShops(session) : await start();
      save(s);
      const body = {
        restaurant_id: s.shops[index].id,
        items,
        total,
        delivery: dest,
      };
      const serialized = JSON.stringify(body);
      if (sessionStorage.body !== serialized) {
        sessionStorage.body = serialized;
        sessionStorage.key = crypto.randomUUID();
      }
      const row = await api("orders", s.customer, body, sessionStorage.key);
      sessionStorage.removeItem(cartKey);
      window.history.replaceState(null, "", window.location.pathname);
      sessionStorage.removeItem("body");
      sessionStorage.removeItem("drive");
      move(null);
      fix(s.near);
      list([row, ...orders]);
      select(null);
      show("Order");
      window.scrollTo(0, 0);
    });
  }
  const mutate = (fn) =>
    act(async () => {
      const row = await fn();
      list((prev) => prev.map((i) => (i.id === row.id ? { ...i, ...row } : i)));
    });
  const change = (actor, status) =>
    mutate(() => api("orders/" + active.id + "/status", actor, { status }));
  const payment = () =>
    mutate(() => api("pay", session.customer, { id: active.id }));
  const offer = offers.find((f) => f.order_id === active?.id);
  function action() {
    if (!active) return null;
    const paid = active.payment_status === "PAID";
    const button = (label, fn) => (
      <button className="primary wide" disabled={busy} onClick={fn}>
        {label}
        <ArrowRight />
      </button>
    );
    if (role === 0 && !paid)
      return button("Pay " + money(active.total) + " · Mock payment", payment);
    if (!paid) return button("Switch to customer to pay", () => go(0));
    if (role === 1 && active.status === "PLACED")
      return button("Accept order", () =>
        change(kitchen(session, active), "ACCEPTED"),
      );
    if (role === 1 && active.status === "ACCEPTED")
      return button("Mark food ready", () =>
        change(kitchen(session, active), "READY"),
      );
    if (["ACCEPTED", "PLACED"].includes(active.status))
      return button("Open restaurant", () => go(1));
    if (role !== 2) {
      if (role === 0 && drive?.id === active.id && !arrived)
        return <p>Rider en route · Simulated GPS updates every second</p>;
      return button("Open rider view", () => go(2));
    }
    if (active.status === "READY" && !active.rider_id)
      return offer ? (
        button("Accept offer · " + Math.ceil(offer.seconds_left) + "s", () =>
          mutate(() =>
            api(
              rider + "/offers/" + offer.offer_id + "/accept",
              session.rider,
              {},
            ),
          ),
        )
      ) : (
        <p>
          Waiting for dispatch. Expired offers retry after the rider cooldown.
        </p>
      );
    if (active.status === "READY")
      return button("Pick up food", () => change(session.rider, "PICKED_UP"));
    if (drive?.id !== active.id)
      return button("Start simulated ride", () => {
        const next = { id: active.id, start: Date.now() };
        sessionStorage.drive = JSON.stringify(next);
        move(next);
      });
    if (arrived)
      return button("Confirm delivery", () =>
        change(session.rider, "DELIVERED"),
      );
    return (
      <>
        <p>Simulating a 40-second ride. Keep this tab open.</p>
        {button("Track as customer", () => go(0))}
      </>
    );
  }
  const history = (
    <OrderList
      orders={orders}
      selected={o}
      pick={(row) => {
        select(row.id);
        show("Order");
        window.scrollTo(0, 0);
      }}
    />
  );
  const menu = role === 0 && tab === "Menu" && !active;
  return (
    <>
      <header>
        <div className="shell header">
          <button className="brand" onClick={() => go(0)}>
            <svg viewBox="0 0 40 40" width="36">
              <path fill="#e53625" d="M20 10C-6 1-4 38 19 38S46 2 20 10" />
              <path
                fill="#286443"
                d="M20 9Q16 4 20 0L23 2L22 8L32 5L26 11L30 15L21 13L14 19L15 12L7 10L16 8L11 3Z"
              />
            </svg>
            tomato<span>LIVE</span>
          </button>
          <nav>
            {roles.map(([label, Icon], i) => (
              <button
                key={label}
                className={role === i ? "active" : ""}
                onClick={() => go(i)}
              >
                <Icon />
                {label}
                {((i === 2 && offer) ||
                  (i === 1 &&
                    active?.status === "PLACED" &&
                    active.payment_status === "PAID")) && <i />}
              </button>
            ))}
          </nav>
          <div className="utility">
            {role === 0 ? (
              <button onClick={() => show("History")}>
                <History />
                Orders
              </button>
            ) : (
              <span className="badge">{hosted ? "Hosted demo" : "Local demo"}</span>
            )}
            <span className="avatar">{["C", "K", "R", "A"][role]}</span>
          </div>
        </div>
      </header>
      <main className="shell">
        {(error || network) && (
          <div className="alert" role="alert">
            {error || network}{" "}
            <button
              onClick={() => {
                warn("");
                refreshNow();
              }}
            >
              Retry
            </button>
            {network.includes("expired") && (
              <button
                onClick={() => {
                  sessionStorage.clear();
                  location.reload();
                }}
              >
                New session
              </button>
            )}
          </div>
        )}
        {loading ? (
          <h2>Loading your orders…</h2>
        ) : menu ? (
          <Storefront place={place} busy={busy} />
        ) : role === 3 ? (
          <Admin
            {...{ orders, active, session, loc, online, attempts, o, history }}
          />
        ) : role === 0 && tab === "History" ? (
          <>
            <button className="back" onClick={() => go(0)}>
              <ArrowLeft />
              {active ? "Current order" : "Menu"}
            </button>
            <h1>Order history</h1>
            {history}
          </>
        ) : (
          <>
            {role === 0 && (
              <button className="back" onClick={() => go(0)}>
                <ArrowLeft />
                {active ? "Current order" : "All restaurants"}
              </button>
            )}
            <div className="bar title">
              <h1>{["Your delivery", "Kitchen orders", "Rider desk"][role]}</h1>
              {role === 2 && (
                <span className="badge">
                  {online ? "Online" : "Offline"} ·{" "}
                  {active?.rider_id || offer ? 1 : 0} /{" "}
                  {session?.rider.capacity || 1} slots
                </span>
              )}
            </div>
            {!o ? (
              <div className="paper empty">
                <ShoppingBag size={42} />
                <h2>No orders yet</h2>
                <p>Place an order as a customer to start this demo.</p>
                <button className="primary" onClick={() => go(0)}>
                  Browse restaurants
                </button>
              </div>
            ) : (
              <div className="layout order">
                <div>
                  <article className="paper">
                    <div className="bar">
                      <div className="eyebrow">
                        {restaurantName(o)} · {short(o)} · {time(o.created_at)}
                      </div>
                      <span className="badge">{o.payment_status}</span>
                    </div>
                    <h2>{state(o)}</h2>
                    {!terminal(o) && role !== 1 && (
                      <>
                        <div className="bar eta">
                          <b>
                            {snap?.eta_minutes != null
                              ? `${snap.eta_minutes} min · ${snap.distance_km} km`
                              : "Park Street → Chowringhee"}
                          </b>
                          <small>
                            <Radio />
                            {snap ? "Live tracking" : "Connecting"}
                          </small>
                        </div>
                        <TripMap
                          road={session.road}
                          near={session.near}
                          location={role === 2 ? loc : snap?.location}
                        />
                      </>
                    )}
                    <div className="timeline">
                      {timeline.map((v) => (
                        <div key={v.status}>
                          <Check />
                          {v.status.replace("_", " ")}
                          <small>{time(v.stamp)}</small>
                        </div>
                      ))}
                    </div>
                    {role === 1 &&
                      attempts.map((v) => (
                        <p key={v.created_at}>
                          Rider offer · {v.status} · {time(v.created_at)}
                        </p>
                      ))}
                  </article>
                  {role === 0 ? (
                    <Support key={o.id} order={o} customer={session.customer} />
                  ) : (
                    history
                  )}
                </div>
                <aside className="paper bag">
                  <h2>Order {short(o)}</h2>
                  {o.items.map((i) => (
                    <div key={i.id} className="bar line">
                      <span>
                        {i.quantity} × {i.name}
                      </span>
                      <b>{money(i.price * i.quantity)}</b>
                    </div>
                  ))}
                  <div className="bar line">
                    <b>Total</b>
                    <b>{money(o.total)}</b>
                  </div>
                  {!terminal(o) ? (
                    action()
                  ) : (
                    <button className="primary wide" onClick={() => go(0)}>
                      {active ? "Current order" : "All restaurants"}
                    </button>
                  )}
                  {role === 0 && !terminal(o) && o.status !== "PICKED_UP" && (
                    <button
                      className="wide secondary"
                      disabled={busy}
                      onClick={() => change(session.customer, "CANCELLED")}
                    >
                      Cancel order
                    </button>
                  )}
                  {role === 2 && active?.status === "PICKED_UP" && arrived && (
                    <p>The rider has reached Chowringhee.</p>
                  )}
                </aside>
              </div>
            )}
          </>
        )}
      </main>
      <footer className="shell bar">
        <small>Mock payments and simulated GPS</small>
        <a href={hosted ? "/docs" : "http://127.0.0.1:3000/d/tomato"} target="_blank">
          {hosted ? "API docs" : "Grafana"} <ExternalLink />
        </a>
      </footer>
    </>
  );
}
function OrderList({ orders, selected, pick }) {
  return (
    <section className="paper history">
      <h2>Recent orders</h2>
      {orders.length === 0 && <p>Orders from this tab will appear here.</p>}
      {orders.map((row) => (
        <button
          key={row.id}
          className={"bar line " + (row.id === selected?.id ? "chosen" : "")}
          onClick={() => pick(row)}
        >
          <b>
            {restaurantName(row)} · {short(row)}
          </b>
          <small>{time(row.created_at)}</small>
          <span>{state(row)}</span>
          <b>{money(row.total)}</b>
        </button>
      ))}
    </section>
  );
}
function Support({ customer, order }) {
  const [answer, set] = useState(""),
    [busy, wait] = useState(false);
  return (
    <section className="paper">
      <h2>
        <MessageCircle />
        Order support
      </h2>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          wait(true);
          try {
            const result = await api("support/ask", customer, {
              order_id: order.id,
              question: e.target.question.value,
            });
            set(
              result.answer +
                " · " +
                (result.mode === "groq" ? "Groq" : "Verified fallback"),
            );
          } catch (e) {
            set(e.message);
          } finally {
            wait(false);
          }
        }}
      >
        <input
          aria-label="Question"
          name="question"
          required
          maxLength="500"
          placeholder="Where is my order?"
        />
        <button disabled={busy} className="primary" aria-label="Ask support">
          <Send />
        </button>
      </form>
      <p aria-live="polite">{busy ? "Checking…" : answer}</p>
    </section>
  );
}
import Platform from "./Platform";
function Admin({ orders, active, session, loc, online, attempts, o, history }) {
  const [platform, switchScope] = useState(false);
  const paid = orders.filter((v) => v.payment_status === "PAID");
  const assigned = orders.filter((v) => v.assigned_at);
  const delay = assigned.reduce(
    (sum, v) => sum + (Date.parse(v.assigned_at) - Date.parse(v.ready_at)),
    0,
  );
  return (
    <>
      <div className="bar title">
        <h1>Operations</h1>
        <a
          className="primary"
          href={hosted ? "/docs" : "http://127.0.0.1:3000/d/tomato"}
          target="_blank"
        >
          {hosted ? "API docs" : "All platform metrics"} <ExternalLink />
        </a>
      </div>
      <div className="filters">
        <button
          className={!platform ? "selected" : ""}
          onClick={() => switchScope(false)}
        >
          This session
        </button>
        <button
          className={platform ? "selected" : ""}
          onClick={() => switchScope(true)}
        >
          Platform
        </button>
      </div>
      {platform ? (
        <Platform />
      ) : (
        <>
          <p>This tab’s demo session · All restaurants</p>
          <div className="stats">
            {Object.entries({
              Orders: orders.length,
              "Paid value": money(paid.reduce((sum, v) => sum + v.total, 0)),
              Delivered: orders.filter((v) => v.status === "DELIVERED").length,
              "Mean assignment": assigned.length
                ? (delay / assigned.length / 1000).toFixed(1) + " s"
                : "—",
            }).map(([label, num]) => (
              <div className="paper" key={label}>
                <small>{label}</small>
                <h2>{num}</h2>
              </div>
            ))}
          </div>
          <div className="layout">
            <div>
              {history}
              {o && (
                <section className="paper">
                  <h2>Dispatch · {short(o)}</h2>
                  <p>
                    {state(o)} · {o.payment_status}
                  </p>
                  {attempts.length ? (
                    attempts.map((v) => (
                      <div key={v.created_at} className="bar line">
                        <b>{v.status}</b>
                        <span>Offered {time(v.created_at)}</span>
                      </div>
                    ))
                  ) : (
                    <small>No offers recorded</small>
                  )}
                </section>
              )}
            </div>
            <aside className="paper">
              <div className="bar">
                <h2>Rider</h2>
                <span className="badge">{online ? "Online" : "Offline"}</span>
              </div>
              {session ? (
                <>
                  <p>
                    {active?.rider_id
                      ? "Assigned to " + short(active)
                      : "No active assignment"}
                  </p>
                  <TripMap
                    near={session.near}
                    road={session.road}
                    location={online ? loc : null}
                  />
                </>
              ) : (
                <p>Start an order to see the rider.</p>
              )}
            </aside>
          </div>
        </>
      )}
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
