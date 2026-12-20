// Run against an isolated App instance with EA_TEST_URL set.
const assert=require("node:assert/strict");
const {chromium}=require(process.env.EA_PLAYWRIGHT||"playwright");
const url=process.env.EA_TEST_URL;
const out=process.env.EA_PROOF_OUT;
(async()=>{
  assert(url&&new URL(url).hostname==="127.0.0.1");
  const browser=await chromium.launch({executablePath:process.env.EA_EDGE||"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",headless:true});
  try{
    const page=await browser.newPage({viewport:{width:1460,height:925}});
    const errors=[];
    page.on("pageerror",e=>errors.push(e.message));
    page.setDefaultTimeout(12000);
    await page.goto(url+"/?session=evidence");
    await page.waitForFunction(()=>document.querySelector("#out-sensor").options.length>2);
    const test=async(prompt,patterns,shot)=>{
      await page.fill("#prompt",prompt);
      await page.click("#submit-task");
      await page.waitForFunction(q=>document.querySelector(".task-prompt")?.textContent===q&&document.querySelector(".answer"),prompt);
      await page.locator(".proof-head button").click();
      const dialog=page.locator(".proof-dialog");
      const content=await dialog.innerText();
      for(const text of patterns)assert(content.includes(text),text+" missing in "+content.slice(0,600));
      const hasOverflow=await dialog.evaluate(e=>e.scrollWidth>e.clientWidth+1);
      assert(!hasOverflow);
      if(shot&&out)await dialog.screenshot({path:out+"/"+shot+".png"});
      await dialog.locator(".proof-call summary").first().click();
      assert((await dialog.locator("pre").first().innerText()).includes("reply"));
      await page.keyboard.press("Escape");
    };
    await test("I²C 的 SDA 和 SCL 为什么要上拉？",["knowledge","KB-06","UM10204","开漏","来源链接"],"i2c");
    await page.locator(".proof-ref").first().click();
    await page.locator(".proof-selected").waitFor();
    await page.keyboard.press("Escape");
    await test("计算 10kΩ 和 100nF 的 RC 截止频率。",["calculate","1/(2πRC)","159.154","Hz"],"rc");
    await test("创建 10kΩ、100nF、1kHz 的 RC 低通电路。",["circuit_build","circuit_read","修订","理论值"],"canvas");
    await test("查询无对应资料 ZXY38982。",["未命中资料"]);
    await test("查询童诗白 华成英 模拟电子技术基础 教材目录",["仅书目","未读取教材正文"]);
    await test("1V 加在 0Ω 上，按欧姆定律求电流。",["失败","须大于零"]);
    await page.setViewportSize({width:390,height:820});
    await test("反相放大，输入 2kΩ，反馈 22kΩ，理论放大倍数？",["−Rf/Rin","-11"],"narrow");
    assert.deepEqual(errors,[]);
    console.log("Evidence UI passed 7 tasks including compact screen and raw details.");
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
