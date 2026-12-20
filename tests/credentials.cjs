// Start a separate server with a fresh --state directory for this test.
const assert=require("node:assert/strict");
const {chromium}=require(process.env.EA_PLAYWRIGHT || "playwright");
(async()=>{
  const url=process.env.EA_TEST_URL;
  assert(url && new URL(url).hostname==="127.0.0.1");
  const browser=await chromium.launch({executablePath:process.env.EA_EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",headless:true});
  try {
    const page=await browser.newPage();
    const faults=[];
    page.on("pageerror",err=>faults.push(err.message));
    page.setDefaultTimeout(8500);
    const settings=async()=>(await page.request.get(url+"/api/settings")).json();
    assert.equal((await settings()).has_key,false);
    await page.goto(url+"/settings");
    const key=page.locator('[name=key]');
    const state=t=>page.locator("#key-state").filter({hasText:t}).waitFor();
    await state("未保存");
    await key.fill("fixture-one");
    await state("已在本机");
    assert(!(JSON.stringify(await settings())).includes("fixture-one"));
    await page.reload();
    await state("已在本机");
    assert.equal(await key.inputValue(),"");
    await page.locator("[name=provider]").selectOption("OpenAI 兼容");
    await page.locator("[name=base_url]").fill("https://example.invalid/v1");
    await page.locator("#settings-form [type=submit]").click();
    await state("未保存");
    await key.fill("fixture-two");
    await page.locator("#clear-key").click();
    await state("未保存");
    await page.waitForTimeout(1200);
    assert.equal((await settings()).has_key,false);
    await key.fill("fixture-three");
    await page.reload();
    await state("已在本机");
    await page.locator("#clear-key").click();
    await state("未保存");
    assert.deepEqual(faults,[]);
    console.log("Autosave, refresh, endpoint isolation, immediate clear and pagehide passed.");
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1;});
