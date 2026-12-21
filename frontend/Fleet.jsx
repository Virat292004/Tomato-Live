import React, { useEffect, useState, useRef } from "react";
import L from "leaflet";
import { api, short } from "./client";
import { symbol, drawRoad } from "./markers";
import { remainingRoad } from "./route";

export default function Fleet({ actor, storefront }) {
  const [selected, select] = useState(""),
    [data, set] = useState(null),
    [error, warn] = useState("");
  const target = useRef(),
    map = useRef(),
    layer = useRef(),
    fitted = useRef(null);
  useEffect(() => {
    const m = (map.current = L.map(target.current, {
      scrollWheelZoom: false,
    }).setView([22.56, 88.36], 13));
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution:
        '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(m);
    layer.current = L.layerGroup().addTo(m);
    let live = true,
      timer;
    async function update() {
      try {
        const snapshot = await api(
          "admin/live?storefront=" + storefront,
          actor,
        );
        if (live) {
          set(snapshot);
          warn("");
          select((id) => (snapshot.orders.some((o) => o.id === id) ? id : ""));
        }
      } catch (e) {
        if (live) warn(e.message);
      }
      if (live) timer = setTimeout(update, 1500);
    }
    update();
    return () => {
      live = false;
      clearTimeout(timer);
      m.remove();
    };
  }, [actor, storefront]);
  useEffect(() => {
    if (!data) return;
    const group = layer.current;
    group.clearLayers();
    const points = [];
    const { riders, orders, road } = data;
    const byId = new Map(riders.map((r) => [r.rider_id, r]));
    const visible = orders.filter((o) => !selected || selected === o.id);
    const riderIds = new Set(visible.map((o) => o.rider_id));
    function pin(pos, type, title, free = false) {
      points.push(pos);
      return L.marker(pos, {
        title,
        alt: title,
        icon: symbol(type, free),
        zIndexOffset: type === "bike" ? 500 : 0,
      })
        .bindTooltip(title)
        .addTo(group);
    }
    for (const o of visible) {
      const pickup = { lat: o.lat, lng: o.lng };
      const location = byId.get(o.rider_id)?.location;
      const end = road.at(-1);
      const matches =
        o.delivery?.lat === end.lat &&
        o.delivery?.lng === end.lng &&
        L.latLng(pickup).distanceTo(road[0]) < 30;
      const route = matches ? [pickup, ...road.slice(1)] : null;
      if (route)
        drawRoad(
          group,
          remainingRoad(route, o.status === "PICKED_UP" ? location : null),
        );
      if (o.delivery)
        pin(o.delivery, "home", "Customer " + short(o) + " · " + o.status).on(
          "click",
          () => select(o.id),
        );
      pin(pickup, "shop", "Kitchen " + short(o)).on("click", () =>
        select(o.id),
      );
    }
    for (const r of riders) {
      if (!r.location || (selected && !riderIds.has(r.rider_id))) continue;
      const jobs = visible.filter((o) => o.rider_id === r.rider_id);
      const title =
        "Rider " +
        r.rider_id.slice(0, 6) +
        " · " +
        r.occupied +
        "/" +
        r.capacity +
        " slots " +
        jobs.map(short).join(" ");
      const bike = pin(r.location, "bike", title, !r.occupied);
      if (jobs.length) bike.on("click", () => select(jobs[0].id));
    }
    const key =
      selected ||
      [...orders.map((o) => o.id), ...riders.map((r) => r.rider_id)]
        .sort()
        .join(",");
    if (points.length && key !== fitted.current)
      map.current.fitBounds(points, { maxZoom: 16, padding: [40, 40] });
    fitted.current = key;
  }, [data, selected]);
  const chosen = data?.orders.find((o) => o.id === selected);
  return (
    <section className="paper fleet">
      <div className="bar">
        <h2>Live deliveries</h2>
        <select
          aria-label="Follow order"
          value={selected}
          onChange={(e) => select(e.target.value)}
        >
          <option value="">
            All active orders ({data?.orders.length ?? 0})
          </option>
          {data?.orders.map((o) => (
            <option key={o.id} value={o.id}>
              {short(o)} · {o.status}
            </option>
          ))}
        </select>
      </div>
      <div ref={target} className="map" />
      <small>
        Blue home · Customer　 Black shop · Pickup　 Red bike · Occupied　 Green
        bike · Available
      </small>
      {chosen && (
        <p>
          {short(chosen)} · {chosen.status} ·{" "}
          {!chosen.rider_id
            ? "Awaiting assignment"
            : data.riders.some(
                  (r) => r.rider_id === chosen.rider_id && r.location,
                )
              ? "Rider online"
              : "Rider GPS unavailable"}
        </p>
      )}
      {data && !data.orders.length && (
        <p>
          No active deliveries. Place an order in a second tab to follow it
          here.
        </p>
      )}
      {error && <p role="alert">Map updates paused · {error}</p>}
    </section>
  );
}
