const { run, assert, capture, by, click, idle, root } = require("./common.cjs");
const path = require("node:path");
const endpoint = process.env.RETAIL_URL || "";
assert.match(endpoint, /^http:\/\/127\.0\.0\.1:[0-9]+\/v1\/chat\/completions$/);
assert.ok(process.env.RETAIL_MODEL);
async function scenario({ page: p, url }) {
  await p.goto(url + "/retail");
  await idle(p);
  await click(p, "Запустить демо →");
  await p.locator("select[name=state]").first().selectOption("approved");
  await click(p, "Записать решение");
  await click(p, "Ассортимент");
  await click(p, "С LLM · 1");
  await p.locator(".product .badge.draft").waitFor();
  await capture(p, "local-llm");
  assert.ok(await by(p, "С LLM · 0").isDisabled());
  await click(p, "Проверить QA");
  await click(p, "Одобрить");
  await click(p, "Опубликовать");
  await p.locator(".store-item").waitFor();
  assert.match(await p.locator(".store-item").innerText(), /Шапка Лёд/);
  await click(p, "Журнал");
  await p.locator('#search [name="filter"]').selectOption("llm");
  await idle(p);
  await capture(p, "local-events");
  assert.match(await p.locator("#results").innerText(), /Черновик.*мс/);
  console.log("PASS local LLM: generation, quota, review, publication, audit");
}
async function corrected({ page: p, url, restart }) {
  const previous = require(path.join(root, "fixtures/archive/previous.json"));
  await p.goto(url + "/retail");
  await idle(p);
  await click(p, "Запустить демо →");
  for (const name of new Set(previous.map((r) => r.supplier))) {
    const form = p.locator(".supplier").filter({ hasText: name });
    await form.locator("[name=state]").selectOption("approved");
    await form.getByRole("button", { name: "Записать решение" }).click();
    await idle(p);
    await form.locator(".badge.approved").waitFor();
  }
  const expected = new Map();
  for (const old of previous) {
    await click(p, "Ассортимент");
    await p.locator("#search [name=q]").fill(old.sku);
    await p.locator(".pager").first().getByText("1–1 из 1").waitFor();
    await idle(p);
    assert.match(await p.locator(".product").innerText(), new RegExp(old.sku));
    await click(p, "С LLM · " + (previous.length - expected.size));
    const draft = p.locator(".product").first();
    await draft.locator(".badge.draft").waitFor();
    assert.equal(await draft.locator(".issue").count(), 0);
    const [offer, card] = (
      await draft.locator(".compare pre").allTextContents()
    ).map((value) => JSON.parse(value));
    assert.equal(card.sku, old.sku);
    assert.equal(card.source, old.source + "/v2");
    assert.equal(card.stock, offer.stock);
    assert.ok(card.stock > 0 && offer.specs);
    assert.deepEqual(card.features, [offer.specs]);
    expected.set(old.sku, card);
    for (const action of ["Проверить QA", "Одобрить", "Опубликовать"])
      await click(p, action);
    assert.equal(await p.locator(".store-item").count(), expected.size);
  }
  await p.goto((await restart()) + "/retail");
  await idle(p);
  await click(p, "Витрина");
  assert.equal(await p.locator(".store-item").count(), 6);
  for (const [sku, card] of expected) {
    const tile = p.locator(".store-item").filter({ hasText: sku });
    const shelf = await tile.innerText();
    const symbol = card.title.startsWith("Грелка") ? "warmer" : "umbrella";
    assert.equal(
      await tile.locator("use").getAttribute("href"),
      "/retail-icons.svg#" + symbol,
    );
    assert.ok(
      await tile.locator("use").evaluate((icon) => icon.getBBox().width > 0),
    );
    assert.ok(
      shelf.includes(card.features[0]) && shelf.includes(card.stock + " шт."),
    );
  }
  await capture(p, "revised-store", true);
  await click(p, "Журнал");
  await p.locator('#search [name="filter"]').selectOption("error");
  await idle(p);
  assert.equal(await p.locator(".event").count(), 0);
  console.log(
    "PASS local LLM: six revised SKUs, source checks, QA, approval, storefront after restart, zero error events",
  );
}
async function all() {
  const provider = {
    RETAIL_URL: endpoint,
    RETAIL_MODEL: process.env.RETAIL_MODEL,
  };
  await run(scenario, { ...provider, RETAIL_MAX_CALLS: "1" });
  await run(corrected, { ...provider, RETAIL_MAX_CALLS: "6" });
}
all().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
