import http from "k6/http";
import { check, sleep } from "k6";

// Run: k6 run -e BASE_URL=http://localhost:8000 infra/loadtest/k6_apila.js
export const options = {
  stages: [
    { duration: "15s", target: 20 },
    { duration: "45s", target: 50 },
    { duration: "15s", target: 0 },
  ],
  thresholds: {
    http_req_failed: ["rate<0.01"],
    http_req_duration: ["p(95)<250"],
  },
};

const BASE = __ENV.BASE_URL || "http://localhost:8000";

export function setup() {
  const res = http.post(`${BASE}/api/v1/auth/dev-token`, "{}", {
    headers: { "Content-Type": "application/json" },
  });
  return { token: res.json("access_token") };
}

export default function (data) {
  const headers = { Authorization: `Bearer ${data.token}` };
  const h = http.get(`${BASE}/health`);
  check(h, { "health 200": (r) => r.status === 200 });

  const ov = http.get(`${BASE}/api/v1/dashboard/overview`, { headers });
  check(ov, { "overview 200": (r) => r.status === 200 });

  const s = http.get(`${BASE}/api/v1/evidence/search?product_code=PAY-CORE&q=idempotency`, { headers });
  check(s, { "search 200": (r) => r.status === 200 });

  sleep(0.2);
}
