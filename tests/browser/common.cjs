const { chromium } = require("playwright");
const fs = require("node:fs"),
  path = require("node:path"),
  os = require("node:os");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const assert = require("node:assert/strict");
const root = path.resolve(__dirname, "../..");
const shots = process.env.SCREEN_DIR;
function capture(page, name, fullPage = false) {
  if (!shots) return;
  fs.mkdirSync(shots, { recursive: true });
  return page.screenshot({ path: path.join(shots, name + ".png"), fullPage });
}
async function run(scenario, env = {}) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "lavka-"));
  const clean = Object.fromEntries(
    Object.entries(process.env).filter(([k]) => !k.startsWith("RETAIL_")),
  );
  let child, browser, page;
  const errors = [];
  async function stop() {
    if (child && child.exitCode === null && child.signalCode === null) {
      child.kill();
      await once(child, "exit");
    }
  }
  async function start() {
    await stop();
    child = spawn(process.env.PYTHON || "python3", ["-u", "server.py"], {
      cwd: root,
      env: {
        ...clean,
        LAVKA_DB: path.join(tmp, "game.sqlite"),
        LAVKA_PORT: "0",
        ...env,
      },
    });
    child.stderr.resume();
    const [line] = await once(child.stdout, "data", {
      signal: AbortSignal.timeout(8000),
    });
    const url = line.toString().trim();
    assert.match(url, /^http:\/\/127\.0\.0\.1:\d+$/);
    return url;
  }
  try {
    const url = await start();
    browser = await chromium.launch({
      executablePath: process.env.CHROME || undefined,
      headless: true,
    });
    const context = await browser.newContext({
      viewport: { width: 1180, height: 800 },
      locale: "ru-RU",
    });
    context.setDefaultTimeout(4500);
    context.on("page", (p) => {
      p.on("pageerror", (err) => errors.push(err.message));
      p.on("console", (msg) => {
        if (
          msg.type() === "error" &&
          !msg.text().includes("Failed to load resource")
        )
          errors.push(msg.text());
      });
      p.on("dialog", (d) => d.accept());
    });
    page = await context.newPage();
    await scenario({ page, url, context, restart: start });
    assert.deepEqual(errors, []);
  } catch (err) {
    console.error(errors);
    if (page && !page.isClosed()) {
      await capture(page, "failure");
      console.error((await page.locator("body").innerText()).slice(0, 600));
    }
    throw err;
  } finally {
    await browser?.close();
    await stop();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
}
const by = (page, name) =>
  page.getByRole("button", { name, exact: true }).first();
const idle = async (page) =>
  page.locator('#results[aria-busy="false"]').waitFor({ state: "attached" });
async function click(page, name) {
  await by(page, name).click();
  await idle(page);
}
module.exports = { run, assert, capture, by, idle, click, root };
