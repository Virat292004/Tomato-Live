import { symbol, drawRoad } from "./markers";
import { remainingRoad } from "./route";
import React, { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { dest } from "./client";
export default function TripMap({ near, location, road }) {
  const container = useRef(),
    map = useRef(),
    marker = useRef(),
    lines = useRef();
  useEffect(() => {
    const m = (map.current = L.map(container.current, {
      scrollWheelZoom: false,
    }));
    const coords = [near, dest];
    m.fitBounds(road || coords, { padding: [58, 50], maxZoom: 16 });
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution:
        '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(m);
    lines.current = L.layerGroup().addTo(m);
    coords.forEach((pos, i) =>
      L.marker(pos, {
        icon: L.divIcon({
          className: "",
          iconAnchor: [38, 32],
          html: '<span class="pin">' + (i ? "Customer" : "Kitchen") + "</span>",
        }),
      }).addTo(m),
    );
    const observer = new ResizeObserver(() => m.invalidateSize());
    observer.observe(container.current);
    return () => {
      observer.disconnect();
      m.remove();
      marker.current = null;
    };
  }, [near, road]);
  useEffect(() => {
    lines.current.clearLayers();
    drawRoad(lines.current, remainingRoad(road || [near, dest], location));
    if (!location) {
      marker.current?.remove();
      marker.current = null;
      return;
    }
    if (!marker.current)
      marker.current = L.marker(location, {
        zIndexOffset: 500,
        icon: symbol("bike"),
        title: "Delivery rider",
        alt: "Delivery rider",
      }).addTo(map.current);
    marker.current.setLatLng(location);
  }, [location, near, road]);
  return (
    <>
      <div className="map" ref={container} />
      <small>
        {location
          ? `Simulated GPS · ${location.lat.toFixed(5)}, ${location.lng.toFixed(5)}`
          : "Kolkata · Simulated route"}{" "}
        · {road ? "Road route via OSRM" : "Straight-line estimate"}
      </small>
    </>
  );
}
