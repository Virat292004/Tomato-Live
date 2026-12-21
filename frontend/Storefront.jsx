import React, { useState, useEffect } from "react";
import { MapPin, Search, ArrowRight, ArrowLeft } from "lucide-react";
import { restaurants, menu } from "./client";
import Menu from "./Menu";

export default function Storefront({ place, busy }) {
  const [hash, navigate] = useState(window.location.hash);
  const [query, search] = useState("");
  useEffect(() => {
    function sync() {
      navigate(window.location.hash);
      window.scrollTo(0, 0);
    }
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  const index = restaurants.findIndex((r) => hash === "#/restaurant/" + r.slug);
  if (index >= 0) {
    const restaurant = restaurants[index];
    return (
      <>
        <a href="#/" className="back">
          <ArrowLeft />
          All restaurants
        </a>
        <Menu
          key={restaurant.slug}
          restaurant={restaurant}
          index={index}
          busy={busy}
          place={place}
        />
      </>
    );
  }
  const results = restaurants.filter((r) =>
    [r.name, r.cuisine, ...r.dishes.map((id) => menu[id][0])]
      .join(" ")
      .toLowerCase()
      .includes(query.trim().toLowerCase()),
  );
  return (
    <>
      <div className="banner">
        <div>
          <div className="eyebrow">
            <MapPin /> DELIVERING TO CHOWRINGHEE
          </div>
          <h1>What’s cooking, Kolkata?</h1>
          <label className="search">
            <Search />
            <input
              aria-label="Search restaurants or dishes"
              type="search"
              value={query}
              onChange={(e) => search(e.target.value)}
              placeholder="Search restaurants or dishes"
            />
          </label>
        </div>
      </div>
      <div className="bar discover">
        <h2>Restaurants near you</h2>
        <small>
          {results.length} {results.length === 1 ? "restaurant" : "restaurants"}
        </small>
      </div>
      <div className="restaurants">
        {results.map((r) => {
          const cover = r.dishes[0];
          const count = Object.values(
            JSON.parse(sessionStorage["cart:" + r.slug] || "{}"),
          ).reduce((a, b) => a + b, 0);
          return (
            <a
              key={r.slug}
              href={"#/restaurant/" + r.slug}
              className="restaurant"
            >
              <div
                className={"photo " + (cover >= 6 ? "special" : "")}
                style={{
                  "--x": (cover % 3) * 50 + "%",
                  "--y": cover % 6 < 3 ? "0%" : "100%",
                }}
              >
                <div />
              </div>
              <div className="restaurant-copy">
                <h3>{r.name}</h3>
                <p>{r.cuisine}</p>
                <div className="bar">
                  <small>
                    {count
                      ? count + " in bag"
                      : "From ₹" +
                        Math.min(...r.dishes.map((id) => menu[id][1]))}
                  </small>
                  <span>
                    View menu <ArrowRight />
                  </span>
                </div>
              </div>
            </a>
          );
        })}
      </div>
      {!results.length && (
        <p>
          No matching restaurants.{" "}
          <button onClick={() => search("")}>Clear search</button>
        </p>
      )}
    </>
  );
}
