// Private stats with synthetic match data. All HTTP is intercepted locally.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require(process.argv[2] || "playwright");
const root = path.join(__dirname, "../static");
const cursor = "20260909001011000000-" + "0".repeat(32);
const first = {
  client_id: "0".repeat(32), match_id: null, status: "pending", reason: "missing_battle_start",
  my_side: "client", winner: "guest", host_char: 7, guest_char: 4,
  host_profile: "<b>private</b>", guest_profile: "Guest", host_wins: 1, guest_wins: 2,
  client_played_at: Date.parse("2026-09-09T07:08:09+09:00") / 1000,
  received_at: Date.parse("2026-09-09T09:10:11+09:00") / 1000,
};
const second = {
  ...first, client_id: "1".repeat(32), match_id: "f".repeat(32), status: "conflict",
  reason: "result_disagreement", my_side: "host", winner: "host", host_wins: 2,
  guest_wins: 0, client_played_at: null, guest_char: null,
};
const confirmed = {
  id: "d".repeat(32), client_id: "e".repeat(32), my_side: "host", winner: "guest",
  host_char: 4, guest_char: 1, guest_profile: "Canonical", ranked: true,
  played_at: first.client_played_at + 60,
};
const urlFor = lang => "https://asobby.test/stats?lang=" + lang;
(async () => {
  const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH,
    ...(process.platform === "win32" ? { channel: "msedge" } : {}) });
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(5000);
    let mode = "logged-out";
    const requests = [], errors = [];
    page.on("pageerror", err => errors.push(err.message));
    await page.route("**/*", route => {
      const url = new URL(route.request().url());
      const json = (value, status = 200) => route.fulfill({ status, json: value });
      if (url.hostname !== "asobby.test") return json({}, 503);
      if (url.pathname === "/stats") return route.fulfill({ path: path.join(root, "stats.html") });
      if (url.pathname.startsWith("/static/")) {
        const file = path.join(root, path.basename(url.pathname));
        if (fs.existsSync(file)) return route.fulfill({ path: file });
      }
      if (url.pathname === "/auth/me") return json({ logged_in: false }, 401);
      if (url.pathname === "/posts") return json([]);
      if (url.pathname === "/stats/me") return mode === "logged-out" ? json({}, 401)
        : json({ user: { id: "test", name: "Test", rank: "hard" },
          ranked: { rank: "hard", total: { games: 1, wins: 0, losses: 1, win_rate: 0 } } });
      if (url.pathname === "/stats/me/matches") {
        const since = Number(url.searchParams.get("since"));
        requests.push("matches:" + since);
        const all = [confirmed];
        if (mode === "late") all.push({ ...confirmed, client_id: first.client_id, id: "b".repeat(32),
          winner: "host", ranked: false, played_at: first.client_played_at });
        return json({ user_id: mode === "switched" ? "other" : "test",
          matches: all.filter(row => row.played_at > since), total: all.length });
      }
      if (url.pathname === "/stats/me/unconfirmed") {
        requests.push(url.search);
        const more = url.searchParams.has("before");
        if (mode === "failed" && more) return json({}, 503);
        if (mode === "expired") return json({}, 401);
        if (mode === "incomplete") return json({ user_id: "test", next_cursor: null,
          reports: [{ ...second, winner: null }] });
        if (mode === "many") return json({ user_id: "test", next_cursor: more ? null : cursor,
          reports: Array.from({length: more ? 1 : 100}, (_, i) => ({ ...first,
            client_id: (i + (more ? 100 : 0)).toString(16).padStart(32, "0"),
            client_played_at: confirmed.played_at + 500 - i - (more ? 100 : 0) })) });
        // Same report twice, a report that just confirmed, and an alias with a canonical ID.
        return json({ user_id: mode === "wrong-owner" ? "other" : "test", next_cursor: more ? null : cursor,
          reports: more ? [first, second, { ...first, client_id: confirmed.client_id },
            { ...first, client_id: "3".repeat(32), match_id: confirmed.id }] : [first] });
      }
      return json({});
    });
    await page.goto(urlFor("ja"));
    await page.locator("#gate").waitFor();
    assert.deepEqual(requests, []);
    const records = page.locator("#history-rows tr");
    const rows = page.locator("#unconfirmed-rows tr");
    const more = page.locator("#unconfirmed-more");
    const resync = page.locator("#resync-btn");
    const summary = page.locator(".summary-main");
    for (const lang of ["ja", "en"]) {
      mode = "initial";
      await page.goto(urlFor(lang));
      await page.locator("#unconfirmed-panel summary").click();
      await rows.nth(1).waitFor();
      assert.deepEqual(requests.slice(-3), ["?limit=100", "?limit=100&before=" + cursor, "matches:0"]);
      assert.equal(await rows.count(), 2);
      assert.equal(await records.count(), 3);
      const cells = await rows.first().locator("td").allTextContents();
      assert.match(cells[0], /07:08:09.+09:10:11/);
      assert.match(cells[1], lang === "ja" ? /対戦開始/ : /verify your match start/);
      assert.deepEqual(cells.slice(2), ["Patchouli", "Yuyuko", "<b>private</b>", lang === "ja" ? "○" : "W", "1-2"]);
      assert.equal(await page.locator("#unconfirmed-rows b, #history-rows b").count(), 0);
      assert.match(await records.first().innerText(), lang === "ja" ? /不一致/ : /Conflicting reports/);
      assert.equal(await records.last().locator("small.pending").count(), 1);
      assert.match(await summary.innerText(), /3.*2.*1.*66\.7%/);
      assert.deepEqual(await page.locator(".summary-recent strong").allTextContents(), Array(3).fill("66.7%"));
      assert.match(await page.locator("#ranked-summary").innerText(), /0-1/);
      const facet = page.locator('tr[data-dim="myChar"][data-value="4"] td');
      assert.deepEqual((await facet.allTextContents()).slice(0,4), ["Patchouli","2","1","1"]);
      const profile = page.locator('#facet-opp-profile tr').filter({hasText: "<b>private</b>"});
      await profile.click();
      assert.equal(await records.count(), 1);
      await page.locator(".btn-clear").click();
      await page.locator("#filter-bar input[type=checkbox]").click();
      assert.equal(await records.count(), 1);
      assert.match(await records.innerText(), /Canonical/);
      await page.locator(".btn-clear").click();
      assert.equal(await page.evaluate(() => JSON.stringify(localStorage).includes("private")), false);
      await page.setViewportSize({ width: 390, height: 844 });
      assert.equal(await page.locator("#unconfirmed-list").evaluate(el => el.scrollWidth <= el.clientWidth), true);
      assert.match(await rows.first().locator("td").first().getAttribute("data-label"),
        lang === "ja" ? /対戦終了/ : /time|ended|end/i);
      await page.setViewportSize({ width: 1280, height: 900 });
      mode = "failed";
      await resync.click();
      await page.getByRole("button", { name: lang === "ja" ? "再読み込み" : "Try again" }).waitFor();
      assert.equal(await records.count(), 1);
      assert.equal(await rows.count(), 0);
      assert.match(await page.locator("#unconfirmed-status").innerText(), lang === "ja" ? /確定分のみ/ : /confirmed matches only/);
      mode = "initial";
      await more.click();
      await rows.nth(1).waitFor();
      mode = "late";
      await page.reload();
      await records.nth(2).waitFor();
      assert.deepEqual(requests.slice(-2), ["matches:" + confirmed.played_at, "matches:0"]);
      assert.equal(await records.count(), 3);
      assert.equal(await rows.count(), 1);
      assert.equal(await records.locator("small.pending").count(), 0);
      mode = "incomplete";
      await resync.click();
      await page.waitForFunction(() => allMatches.length === 1 && document.querySelector("#unconfirmed-rows tr"));
      assert.equal(await rows.first().locator("td").nth(5).textContent(), "—");
      assert.equal(await records.count(), 1);
      mode = "many";
      await resync.click();
      await records.nth(99).waitFor();
      assert.match(await summary.innerText(), /102.*101.*1/);
      assert.deepEqual(await page.locator(".summary-recent strong").allTextContents(), Array(3).fill("100.0%"));
      await page.locator("#history-more").click();
      assert.equal(await records.count(), 102);
      mode = lang === "ja" ? "expired" : "switched";
      await resync.click();
      await page.locator("#gate").waitFor();
      assert.equal(await records.count(), 0);
      assert.equal(await page.evaluate(() => allMatches.length), 0);
      await page.evaluate(() => localStorage.clear());
    }
    mode = "wrong-owner";
    await page.goto(urlFor("en"));
    await page.locator("#gate").waitFor();
    assert.equal(await records.count(), 0);
    assert.deepEqual(errors, []);
    console.log("Private reports UI passed in JA/EN");
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
