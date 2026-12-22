const { run, assert, capture, by, click, idle } = require("./common.cjs");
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
run(scenario, {
  RETAIL_URL: endpoint,
  RETAIL_MODEL: process.env.RETAIL_MODEL,
  RETAIL_MAX_CALLS: "1",
}).catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
