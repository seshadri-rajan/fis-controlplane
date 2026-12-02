import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { createServer } from "vite";
import ExcelJS from "exceljs";

let server;
let client;
let format;
let runModel;
let workbookApi;
let authConfig;
let removeLegacyMockWorker;

before(async () => {
  process.env.VITE_AUTH_ENABLED = "false";
  globalThis.location = new URL("http://localhost");
  server = await createServer({
    server: { middlewareMode: true, hmr: false },
    optimizeDeps: { noDiscovery: true },
    appType: "custom",
  });
  client = await server.ssrLoadModule("/src/lib/api/client.ts");
  authConfig = await server.ssrLoadModule("/src/features/auth/authConfig.ts");
  ({ removeLegacyMockWorker } = await server.ssrLoadModule("/src/lib/api/removeLegacyMockWorker.ts"));
  workbookApi = await server.ssrLoadModule("/src/lib/api/calendarWorkbook.ts");
  format = await server.ssrLoadModule("/src/features/home/format.ts");
  runModel = await server.ssrLoadModule("/src/features/home/runModel.ts");
  globalThis.sessionStorage = { getItem: () => null };
});

test("frontend auth configuration defaults off and rejects invalid settings", () => {
  assert.equal(authConfig.parseAuthEnabled(undefined), false);
  assert.equal(authConfig.parseAuthEnabled("false"), false);
  assert.equal(authConfig.parseAuthEnabled("true"), true);
  assert.throws(() => authConfig.parseAuthEnabled("yes"), /VITE_AUTH_ENABLED/);
});

test("auth-disabled requests do not send a stored bearer token", async () => {
  const originalFetch = globalThis.fetch;
  const originalStorage = globalThis.sessionStorage;
  let headers;
  globalThis.sessionStorage = {
    getItem: () => JSON.stringify({ token: "old-token", user: {} }),
  };
  globalThis.fetch = async (_path, options) => {
    headers = options.headers;
    return Response.json({});
  };
  try {
    await client.request("/v1/dags");
    assert.equal(headers.Authorization, undefined);
  } finally {
    globalThis.fetch = originalFetch;
    globalThis.sessionStorage = originalStorage;
  }
});

test("development demo login is frontend-only and keeps no bearer token", async () => {
  const originalFetch = globalThis.fetch;
  const originalStorage = globalThis.sessionStorage;
  const stored = new Map();
  globalThis.fetch = async () => { throw new Error("Demo login must not call an API"); };
  globalThis.sessionStorage = {
    getItem: (key) => stored.get(key) ?? null,
    setItem: (key, value) => stored.set(key, value),
    removeItem: (key) => stored.delete(key),
  };
  try {
    const user = await client.login("admin", "password123");
    assert.deepEqual(user.roles, ["ADMIN"]);
    assert.deepEqual(await client.restoreSession(), user);
    assert.equal(JSON.parse(stored.get("calendar-session")).token, null);
    await assert.rejects(client.login("admin", "wrong"), { status: 401 });
    await assert.rejects(client.login("disabled1", "password123"), { status: 403 });
    await client.logout();
    assert.equal(await client.restoreSession(), null);
  } finally {
    globalThis.fetch = originalFetch;
    globalThis.sessionStorage = originalStorage;
  }
});

test("legacy worker cleanup unregisters only the old mock worker and reports active control", async () => {
  let removed = 0;
  const old = { scriptURL: "http://localhost/mockServiceWorker.js" };
  const unrelated = { scriptURL: "http://localhost/other-worker.js" };
  const registration = (active, unregister) => ({ active, waiting: null, installing: null, unregister });
  const serviceWorker = {
    controller: old,
    getRegistrations: async () => [
      registration(old, async () => { removed++; return true; }),
      registration(unrelated, async () => { throw new Error("Unrelated worker removed"); }),
    ],
  };
  assert.equal(await removeLegacyMockWorker(serviceWorker, "http://localhost"), true);
  assert.equal(removed, 1);
  serviceWorker.controller = null;
  serviceWorker.getRegistrations = async () => [registration(old, async () => false)];
  await assert.rejects(removeLegacyMockWorker(serviceWorker, "http://localhost"), /Could not remove/);
});

after(async () => {
  await server.close();
});

for (const [header, accepted] of [
  ["Calendar date", true],
  ["calendar date", true],
  ["date", true],
  ["DATE", true],
  ["Run date", false],
  [123, false],
  [null, false],
]) {
  test(`workbook heading validation: ${JSON.stringify(header)}`, async () => {
    const workbook = new ExcelJS.Workbook();
    const sheet = workbook.addWorksheet("Dates");
    const year = new Date().getUTCFullYear() + 1;
    sheet.addRow([header]);
    sheet.addRow([`${year}-01-01`]);
    const result = await workbookApi.parseCalendarWorkbook(
      await workbook.xlsx.writeBuffer(), year, false,
    );
    assert.equal(result.valid, accepted);
    if (accepted) assert.equal(result.items[0].date, `${year}-01-01`);
    else assert.match(result.errors[0], /Calendar date.*date/);
  });
}

for (const numberFormat of ["yyyy-mm-dd", "[$-14009]yyyy/mm/dd;@", "m/d/yy"]) {
  test(`native Excel dates are normalized with format ${numberFormat}`, async () => {
    const workbook = new ExcelJS.Workbook();
    const sheet = workbook.addWorksheet("Dates");
    const year = new Date().getUTCFullYear() + 1;
    sheet.addRow(["date"]);
    sheet.addRow([new Date(Date.UTC(year, 0, 1))]);
    sheet.getCell("A2").numFmt = numberFormat;
    const result = await workbookApi.parseCalendarWorkbook(
      await workbook.xlsx.writeBuffer(), year, false,
    );
    assert.equal(result.valid, true);
    assert.deepEqual(result.items, [{
      row: 2,
      value: `${year}-01-01`,
      date: `${year}-01-01`,
      valid: true,
      errors: [],
    }]);
  });
}

test("calendar amendments send ISO dates without reordering", async () => {
  let sent;
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (_path, options) => {
    sent = JSON.parse(options.body);
    return Response.json(sent);
  };
  try {
    const body = client.toWriteRequest({ calendarName: "cal", status: "ACTIVE" }, ["2028-02-29"]);
    await client.updateCalendar("cal", body);
    assert.deepEqual(sent.dates, ["2028-02-29"]);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("business dates and historical timestamps display ISO dates", () => {
  const normalized = runModel.parseBusinessDate("260817");
  assert.equal(format.formatBusinessDate(normalized, "260817"), "2026-08-17");
  const previous = new Date(2026, 7, 17, 14, 5).getTime();
  const now = new Date(2026, 7, 18, 14, 5).getTime();
  assert.match(format.formatClock(previous, now), /^2026-08-17, /);
});
