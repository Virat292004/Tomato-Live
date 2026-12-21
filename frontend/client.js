import { useState, useEffect } from "react";
export const terminal = (o) => ["CANCELLED", "DELIVERED"].includes(o?.status);
export const dest = { lat: 22.555891, lng: 88.3515 };
export const money = (n) => "₹" + (n / 100).toLocaleString("en-IN");
export const short = (o) => "#" + o.id.slice(0, 6).toUpperCase();
export const time = (date) =>
  new Date(date).toLocaleTimeString("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
  });
export const state = (o) =>
  ({
    PLACED: o.payment_status === "PAID" ? "Paid" : "Awaiting payment",
    ACCEPTED: "Preparing",
    READY: o.rider_id ? "Rider assigned" : "Finding rider",
    PICKED_UP: "On the way",
    DELIVERED: "Delivered",
    CANCELLED: "Cancelled",
  })[o.status];
export const menu = [
  [
    "Chicken Biryani",
    295,
    "Slow-cooked chicken, basmati, egg & aloo",
    "Mains",
    false,
  ],
  [
    "Chicken Kathi Roll",
    155,
    "Flaky paratha, charred chicken & lime",
    "Rolls",
    false,
  ],
  [
    "Paneer Butter Masala",
    245,
    "Cottage cheese in a silky tomato gravy",
    "Mains",
    true,
  ],
  [
    "Kosha Mangsho",
    345,
    "Bengali mutton curry with two luchis",
    "Mains",
    false,
  ],
  ["Vegetable Chop", 95, "Crispy beetroot cutlets with kasundi", "Sides", true],
  ["Mishti Doi", 85, "Caramelised yoghurt set in a clay pot", "Dessert", true],
  ["Margherita Pizza", 325, "Tomato, basil & fresh mozzarella", "Pizza", true],
  [
    "Penne Arrabbiata",
    255,
    "Slow-cooked tomatoes, garlic & red chilli",
    "Pasta",
    true,
  ],
  [
    "Cheesy Garlic Bread",
    145,
    "Toasted bread, garlic butter & herbs",
    "Sides",
    true,
  ],
  [
    "Chicken Momos",
    175,
    "Steamed dumplings with red chilli chutney",
    "Momos",
    false,
  ],
  [
    "Vegetable Chow Mein",
    195,
    "Wok-tossed noodles with crunchy vegetables",
    "Noodles",
    true,
  ],
  ["Gulab Jamun", 95, "Two warm dumplings in cardamom syrup", "Dessert", true],
];
export const restaurants = [
  {
    slug: "park-street",
    name: "Park Street Kitchen",
    cuisine: "Bengali · Biryani · Sweets",
    dishes: [0, 3, 4, 5],
  },
  {
    slug: "oven",
    name: "The Corner Oven",
    cuisine: "Italian · Pizza · Pasta",
    dishes: [6, 7, 8],
  },
  {
    slug: "rolls",
    name: "Kathi & Co.",
    cuisine: "Kathi rolls · North Indian",
    dishes: [1, 2, 4, 11],
  },
  {
    slug: "wok",
    name: "Tangra Wok",
    cuisine: "Indo-Chinese · Momos · Noodles",
    dishes: [9, 10, 5],
  },
];
export const restaurantName = (order) =>
  order?.items?.[0]?.restaurant || restaurants[0].name;
export function kitchen(session, order) {
  return (
    session.shops?.find((s) => s.id === order.restaurant_id) || session.shop
  );
}
export async function ensureShops(session) {
  const shops = session.shops || [session.shop];
  if (shops.length === restaurants.length) return session;
  const extra = await api("eval/actors", null, {
    customers: 0,
    riders: 0,
    restaurants: restaurants.length - shops.length,
    near: session.near,
  });
  const expanded = { ...session, shops: [...shops, ...extra.restaurants] };
  sessionStorage.session = JSON.stringify(expanded);
  return expanded;
}
export async function api(path, actor, body, key, signal) {
  const headers = { "X-Demo": "1", "Content-Type": "application/json" };
  if (actor) headers.Authorization = "Bearer " + actor.token;
  if (key) headers["Idempotency-Key"] = key;
  const res = await fetch("/api/" + path, {
    headers,
    signal,
    method: body ? "POST" : "GET",
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    const error = Error(
      data.error?.message ||
        data.detail ||
        "Gateway unavailable. Check the API and demo containers.",
    );
    error.status = res.status;
    throw error;
  }
  if (signal) return res.body.pipeThrough(new TextDecoderStream()).getReader();
  return res.json();
}
export async function start() {
  const { road, fixes } = await api("demo-route");
  const near = road[0];
  const {
    customers: [customer],
    restaurants: shops,
    riders: [rider],
  } = await api("eval/actors", null, {
    customers: 1,
    restaurants: restaurants.length,
    riders: 1,
    rider_capacity: 1,
    near,
  });
  const session = { customer, shop: shops[0], shops, rider, near, road, fixes };
  sessionStorage.setItem("session", JSON.stringify(session));
  return session;
}
export function useTracking(order, customer) {
  const [snap, set] = useState(null);
  useEffect(() => {
    if (!order || terminal(order)) return;
    const controller = new AbortController();
    const { signal } = controller;
    async function connect() {
      while (!signal.aborted) {
        try {
          const reader = await api(
            "orders/" + order.id + "/track",
            customer,
            null,
            null,
            signal,
          );
          let tail = "";
          while (!signal.aborted) {
            const { done, value } = await reader.read();
            if (done) break;
            const lines = (tail + value).split("\n");
            tail = lines.pop();
            for (const line of lines)
              if (line.startsWith("data:")) {
                const data = JSON.parse(line.slice(5));
                set(data);
                if (terminal(data)) return;
              }
          }
        } catch {
          if (!signal.aborted) set(null);
        }
        await new Promise((resolve) => setTimeout(resolve, 1500));
      }
    }
    connect();
    return () => controller.abort();
  }, [order?.id, terminal(order), customer]);
  return snap?.id === order?.id && !terminal(order) ? snap : null;
}
