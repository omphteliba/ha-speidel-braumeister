// Run from the repository root with the three commands in the "Touchscreen controller V2 browser controls" CI job.
// PLAYWRIGHT_CHROMIUM_EXECUTABLE selects an existing local Chromium installation.
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE });
  try {
    const page = await browser.newPage({ viewport: { width: 850, height: 700 }, hasTouch: true });
    await page.setContent("<style>body{width:400px}ha-card{display:block}</style>");
    await page.addScriptTag({ path: path.resolve(__dirname,
      "../custom_components/speidel_braumeister/upgrade-kit-display.js") });
    await page.evaluate(() => {
      const fixture = window.fixture = { calls: [], detached: 0 };
      const canvas = document.createElement("canvas");
      canvas.width = 800;
      canvas.height = 480;
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#606060";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      fixture.frame = { image: canvas.toDataURL().split(",")[1], mime: "image/png", control: true, view: "view-1" };
      const connection = new EventTarget();
      connection.connected = true;
      connection.subscribeMessage = async (send, request) => {
        fixture.watch = request;
        fixture.emit = send;
        send(fixture.frame);
        return () => { fixture.detached++; };
      };
      connection.sendMessagePromise = async msg => { fixture.calls.push(msg); };
      const card = document.createElement("speidel-kit-display");
      card.setConfig({ entity: "image.test_kit_display" });
      card.hass = { connection, language: "en-US" };
      document.body.append(card);
    });
    await page.getByText("Control enabled").waitFor();
    await page.waitForFunction(() => document.querySelector("speidel-kit-display").shadowRoot.querySelector("img").naturalWidth === 800);
    const target = page.getByRole("group", { name: "Braumeister touchscreen controller V2" });
    const b = await target.boundingBox();
    const x = b.x + b.width / 4, y = b.y + b.height / 4;
    await page.mouse.click(x, y);
    await page.touchscreen.tap(x + b.width / 2, y + b.height / 2);
    await page.waitForFunction(() => fixture.calls.filter(m => m.event.kind === "up").length === 2);
    const pairs = await page.evaluate(() => fixture.calls.filter(m => ["down","up"].includes(m.event.kind)));
    assert.deepEqual(pairs.map(m => m.event), [
      { kind:"down", x:200, y:120 }, { kind:"up", x:200, y:120 },
      { kind:"down", x:600, y:360 }, { kind:"up", x:600, y:360 },
    ]);
    assert.ok(pairs.every(m => m.entity_id === "image.test_kit_display" && m.view === "view-1"));

    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x + 40, y + 20);
    await page.waitForFunction(() => fixture.calls.some(m => m.event.kind === "move"));
    await page.mouse.move(b.x + b.width + 3, y);
    await page.mouse.up();
    await page.waitForFunction(() => fixture.calls.some(m => m.event.kind === "cancel"));
    await page.evaluate(() => fixture.emit({ control:false, view:"view-1" }));
    await page.getByText("View only").waitFor();
    const before = await page.evaluate(() => fixture.calls.length);
    await page.touchscreen.tap(x, y);
    assert.equal(await page.evaluate(() => fixture.calls.length), before);
    await page.getByRole("button", { name: "Pause live display" }).click();
    await page.waitForFunction(() => fixture.detached === 1);
    await page.getByRole("button", { name: "Resume live display" }).click();
    await page.getByText("Control enabled").waitFor();
    await page.evaluate(() => {
      const card = document.querySelector("speidel-kit-display");
      card.hass = { connection: card.connection, language: "de" };
    });
    await page.getByText("Bedienbar").waitFor();
    await page.getByRole("img", { name: "Livebild der Touchscreen-Steuerung V2" }).waitFor();
    await page.getByRole("button", { name: "Livebild pausieren" }).waitFor();
    await page.evaluate(() => document.querySelector("speidel-kit-display").remove());
    await page.waitForFunction(() => fixture.detached === 2);
    console.log("Mouse and touch coordinates, drag, cancellation, view-only mode and unsubscribe passed.");
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
