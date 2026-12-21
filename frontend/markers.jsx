import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { Bike, House, Store } from "lucide-react";
import L from "leaflet";
const symbols = { bike: Bike, home: House, shop: Store };
export function symbol(type, available = false) {
  const Icon = symbols[type];
  return L.divIcon({
    className: "map-symbol " + type + (available ? " available" : ""),
    iconSize: [34, 34],
    iconAnchor: [17, 17],
    html: renderToStaticMarkup(<Icon size={21} strokeWidth={2.4} />),
  });
}
export function drawRoad(layer, path) {
  if (path.length < 2) return;
  L.polyline(path, {
    color: "#fff",
    weight: 8,
    opacity: 0.92,
    interactive: false,
  }).addTo(layer);
  L.polyline(path, {
    className: "road-left",
    color: "#d93122",
    weight: 4.5,
    smoothFactor: 0,
    interactive: false,
  }).addTo(layer);
}
