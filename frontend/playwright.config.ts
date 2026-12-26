import { defineConfig, devices } from "@playwright/test";
import { existsSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

// Throw-away database: the tests create and delete records freely.
const tmp = process.env.NAVI_E2E_TMP ?? mkdtempSync(path.join(tmpdir(), "navi-e2e-"));
process.env.NAVI_E2E_TMP = tmp;
const API = 8198;
const APP = 3198;
const venv = path.resolve(__dirname, "../backend/.venv-locale/bin/python");
const python = process.env.NAVI_PYTHON ?? (existsSync(venv) ? venv : "python");

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  workers: 1,
  reporter: "list",
  use: { baseURL: `http://localhost:${APP}`, trace: "off" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    { name: "mobile", use: { ...devices["Desktop Chrome"], viewport: { width: 390, height: 844 }, hasTouch: true } },
  ],
  webServer: [
    {
      command: `"${python}" -m uvicorn app.main:app --host 127.0.0.1 --port ${API} --log-level warning`,
      cwd: "../backend",
      url: `http://127.0.0.1:${API}/api/v1/stato`,
      env: { DATABASE_URL: `sqlite:///${tmp}/navi.db`, OSSERVA_CARTELLA: "false", PROVIDER_MODE: "locale", CARTELLA_IN_ARRIVO: `${tmp}/inbox` },
    },
    { command: `node node_modules/next/dist/bin/next start -H 127.0.0.1 -p ${APP}`, url: `http://127.0.0.1:${APP}`, env: { BACKEND_ORIGIN: `http://127.0.0.1:${API}` } },
  ],
});
