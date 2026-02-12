import axios from "axios";

const client = axios.create({
  baseURL: import.meta.env.VITE_BACKEND_URL || "http://localhost:8000/api"
});

export async function fetchOrder(orderNumber) {
  const { data } = await client.get(`/orders/${orderNumber}`);
  return data;
}

export async function markPaid(orderNumber, method) {
  const { data } = await client.patch(`/orders/${orderNumber}/payment`, {
    payment_method: method,
    status: "paid"
  });
  return data;
}

export function createOrdersWebSocket(onMessage) {
  const base = (import.meta.env.VITE_WS_URL || "ws://localhost:8000/ws/orders").trim();
  const ws = new WebSocket(base);
  ws.onmessage = (event) => onMessage(event.data);
  return ws;
}
