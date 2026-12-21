import React, { useState, useEffect, useRef } from "react";
import Fleet from "./Fleet";
import { api, money, short, time } from "./client";
import { LogOut, LockKeyhole } from "lucide-react";

export default function Platform() {
  const [actor, login] = useState(null),
    [data, set] = useState(null),
    [error, warn] = useState(""),
    [loading, wait] = useState(false),
    [page, turn] = useState(0),
    [storefront, scope] = useState(true),
    [filter, choose] = useState("All");
  useEffect(() => {
    if (!actor) return;
    let live = true,
      timer;
    async function load() {
      try {
        const [summary, orders, delays] = await Promise.all(
          [
            "dashboard",
            "orders?limit=51&offset=" +
              page * 50 +
              (filter === "All" ? "" : "&status=" + filter),
            "delays",
          ].map((x) =>
            api(
              "admin/" +
                x +
                (x.includes("?") ? "&" : "?") +
                "storefront=" +
                storefront,
              actor,
            ),
          ),
        );
        if (live) {
          set({ summary, orders, delays });
          warn("");
        }
      } catch (e) {
        if (live) {
          warn(e.message);
          if (e.status === 403 || e.status === 401) {
            login(null);
            scope(true);
            turn(0);
            choose("All");
            set(null);
          }
        }
      }
      if (live) timer = setTimeout(load, 5000);
    }
    load();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [actor, page, filter, storefront]);
  async function submit(e) {
    e.preventDefault();
    const form = e.currentTarget;
    const credentials = Object.fromEntries(new FormData(form));
    wait(true);
    warn("");
    try {
      const account = await api("auth/login", null, credentials);
      const user = await api("auth/me", account);
      if (user.role !== "ADMIN")
        throw Error("This account does not have administrator access.");
      form.reset();
      login(account);
    } catch (e) {
      warn(e.message);
    } finally {
      wait(false);
    }
  }
  if (!actor)
    return (
      <section className="paper login">
        <h2>
          <LockKeyhole />
          Administrator sign-in
        </h2>
        <p>
          Use an existing administrator account for platform-wide records. Demo
          identities have no administrator permissions.
        </p>
        <form onSubmit={submit}>
          <label>
            Email
            <input name="email" type="email" autoComplete="username" required />
          </label>
          <label>
            Password
            <input
              name="password"
              type="password"
              autoComplete="current-password"
              required
            />
          </label>
          <button disabled={loading} className="primary">
            {loading ? "Checking…" : "Sign in"}
          </button>
        </form>
        {error && <p role="alert">{error}</p>}
      </section>
    );
  if (!data) return <p>{error || "Loading platform activity…"}</p>;
  const { summary: s, orders, delays } = data;
  return (
    <>
      <div className="bar">
        <small>
          {storefront ? "Storefront only" : "Tests, simulations and API demos"}{" "}
          · Map every 1.5 s · Tables every 5 s
        </small>
        <button
          onClick={() => {
            login(null);
            scope(true);
            turn(0);
            choose("All");
            set(null);
          }}
        >
          <LogOut />
          Sign out
        </button>
      </div>
      {error && <p role="alert">Updates paused · {error}</p>}
      <div className="filters">
        {[true, false].map((value) => (
          <button
            key={String(value)}
            className={storefront === value ? "selected" : ""}
            onClick={() => {
              if (value !== storefront) {
                set(null);
                turn(0);
                choose("All");
                scope(value);
              }
            }}
          >
            {value ? "Storefront" : "Tests & simulations"}
          </button>
        ))}
      </div>
      <div className="stats">
        {Object.entries({
          "Orders · all time": s.orders,
          "Mock payments · paid orders": s.paid,
          "Online riders": s.riders,
          "Waiting for dispatch": s.waiting,
        }).map(([name, value]) => (
          <div className="paper" key={name}>
            <small>{name}</small>
            <h2>{value}</h2>
          </div>
        ))}
      </div>
      <p>
        {storefront
          ? "Orders placed through the restaurant website. Tests and simulations are excluded."
          : "Includes automated tests, simulations, direct API calls and legacy demo records."}
      </p>
      <Fleet key={String(storefront)} actor={actor} storefront={storefront} />
      <div className="layout" style={{ marginTop: 20 }}>
        <div>
          <section className="paper">
            <div className="bar">
              <h2>Order history</h2>
              <select
                aria-label="Filter status"
                value={filter}
                onChange={(e) => {
                  turn(0);
                  choose(e.target.value);
                }}
              >
                {[
                  "All",
                  "PLACED",
                  "ACCEPTED",
                  "READY",
                  "PICKED_UP",
                  "DELIVERED",
                  "CANCELLED",
                ].map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            </div>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Order</th>
                    <th>Status</th>
                    <th>Payment</th>
                    <th>Total</th>
                    <th>Rider</th>
                  </tr>
                </thead>
                <tbody>
                  {orders.slice(0, 50).map((row) => (
                    <tr key={row.id}>
                      <td>{short(row)}</td>
                      <td>{row.status}</td>
                      <td>{row.payment_status}</td>
                      <td>{money(row.total)}</td>
                      <td>{row.rider_id?.slice(0, 6) || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="bar paging">
              <button disabled={!page} onClick={() => turn(page - 1)}>
                Previous
              </button>
              <small>Page {page + 1}</small>
              <button
                disabled={orders.length <= 50}
                onClick={() => turn(page + 1)}
              >
                Next
              </button>
            </div>
          </section>
        </div>
        <aside className="paper">
          <h2>Support checks</h2>
          <p>Delay classifications recorded when customers asked for help.</p>
          <div className="scroll">
            {delays.length === 0
              ? "No checks recorded"
              : delays.map((row, i) => (
                  <div className="line" key={i}>
                    <div className="bar">
                      <b>{short({ id: row.order_id })}</b>
                      <small>{time(row.stamp)}</small>
                    </div>
                    <p>{row.delay.replaceAll("_", " ")}</p>
                  </div>
                ))}
          </div>
        </aside>
      </div>
    </>
  );
}
