import React, { useState } from "react";
import { menu as catalogue, money } from "./client";
import {
  Plus,
  Minus,
  MapPin,
  ShoppingBag,
  ArrowRight,
  Leaf,
  ChevronDown,
} from "lucide-react";
export default function Menu({ place, busy, restaurant, index }) {
  const menu = restaurant.dishes.map((id) => catalogue[id]);
  const cartKey = "cart:" + restaurant.slug;
  const [cart, set] = useState(() =>
    JSON.parse(sessionStorage[cartKey] || "{}"),
  );
  const [category, filter] = useState("All dishes"),
    [veg, toggle] = useState(false);
  const items = menu.flatMap(([name, price], id) =>
    cart[id]
      ? [
          {
            id,
            name,
            restaurant: restaurant.name,
            quantity: cart[id],
            price: price * 100,
          },
        ]
      : [],
  );
  const total = items.reduce((a, i) => a + i.price * i.quantity, 0);
  const count = items.reduce((a, i) => a + i.quantity, 0);
  function change(id, delta) {
    const next = { ...cart, [id]: Math.min(20, (cart[id] || 0) + delta) };
    sessionStorage[cartKey] = JSON.stringify(next);
    set(next);
  }
  function quantity(id) {
    const name = menu[id][0];
    return cart[id] ? (
      <div className="qty">
        <button
          disabled={busy}
          aria-label={"Remove " + name}
          onClick={() => change(id, -1)}
        >
          <Minus />
        </button>
        {cart[id]}
        <button
          disabled={busy || cart[id] >= 20}
          aria-label={"Add " + name}
          onClick={() => change(id, 1)}
        >
          <Plus />
        </button>
      </div>
    ) : (
      <button
        className="add"
        disabled={busy}
        aria-label={"Add " + name}
        onClick={() => change(id, 1)}
      >
        Add <Plus />
      </button>
    );
  }
  return (
    <>
      <div className="shop-heading">
        <div>
          <div className="eyebrow">
            <MapPin /> PARK STREET, KOLKATA
          </div>
          <h1>{restaurant.name}</h1>
          <div className="tags">{restaurant.cuisine}</div>
        </div>
      </div>
      <div className="layout">
        <div>
          <div className="bar">
            <h2>Our menu</h2>
            <button
              className={"veg " + (veg ? "on" : "")}
              aria-pressed={veg}
              onClick={() => toggle(!veg)}
            >
              <Leaf />
              Veg only <em />
            </button>
          </div>
          <div className="filters">
            {["All dishes", ...new Set(menu.map((m) => m[3]))].map((x) => (
              <button
                key={x}
                className={x === category ? "selected" : ""}
                onClick={() => filter(x)}
              >
                {x}
              </button>
            ))}
          </div>
          <div className="grid">
            {menu.map(
              ([name, price, desc, cat, v], id) =>
                (category === "All dishes" || cat === category) &&
                (!veg || v) && (
                  <article className="dish" key={name}>
                    <div
                      className={
                        "photo " + (restaurant.dishes[id] >= 6 ? "special" : "")
                      }
                      style={{
                        "--x": (restaurant.dishes[id] % 3) * 50 + "%",
                        "--y": restaurant.dishes[id] % 6 < 3 ? "0%" : "100%",
                      }}
                    >
                      <div />
                    </div>
                    <div className="copy">
                      <h3>
                        <span
                          className={"diet " + (v ? "green" : "")}
                          aria-label={v ? "Vegetarian" : "Non vegetarian"}
                        />
                        {name}
                      </h3>
                      <p>{desc}</p>
                      <div className="bar">
                        <b>₹{price}</b>
                        {quantity(id)}
                      </div>
                    </div>
                  </article>
                ),
            )}
          </div>
          {!menu.some(
            (m) =>
              (category === "All dishes" || category === m[3]) &&
              (!veg || m[4]),
          ) && (
            <p>
              No vegetarian dishes in this section.{" "}
              <button onClick={() => filter("All dishes")}>
                See all dishes
              </button>
            </p>
          )}
        </div>
        <aside className="paper bag" id="bag">
          <div className="bar">
            <h2>
              <ShoppingBag />
              Your bag
            </h2>
            <span className="badge">
              {count} {count === 1 ? "item" : "items"}
            </span>
          </div>
          {!count ? (
            <div className="empty">
              <img src="/bag.svg" width="144" alt="" />
              <h3>Your bag is empty</h3>
              <p>Add a few favourites from the menu to get started.</p>
            </div>
          ) : (
            <>
              {items.map((i) => (
                <div key={i.id} className="line">
                  <b>{i.name}</b>
                  <div className="bar">
                    {quantity(i.id)}
                    <b>{money(i.price * i.quantity)}</b>
                  </div>
                </div>
              ))}
              <div className="bar line">
                <b>Total</b>
                <b>{money(total)}</b>
              </div>
              <button
                className="primary wide"
                disabled={busy}
                onClick={() => place(items, total, index, cartKey)}
              >
                Place order <ArrowRight />
              </button>
            </>
          )}
          <div className="address">
            <MapPin />
            <div>
              <small>Deliver to</small>
              <b>Chowringhee, Kolkata</b>
            </div>
          </div>
        </aside>
      </div>
      {count > 0 && (
        <button
          className="floating"
          onClick={() =>
            document
              .getElementById("bag")
              .scrollIntoView({ behavior: "smooth" })
          }
        >
          <ShoppingBag />
          View bag · {count} <b>{money(total)}</b>
          <ChevronDown />
        </button>
      )}
    </>
  );
}
