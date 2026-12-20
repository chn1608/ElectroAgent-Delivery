require('fs').mkdirSync('.local/test-results/figures',{recursive:true});
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {chromium}=require(process.env.EA_PLAYWRIGHT || 'playwright');
const url=process.env.EA_URL || 'http://127.0.0.1:8765';
const sid='browser-'+Date.now();
const edge=process.env.EA_EDGE || 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
(async()=>{
  const browser=await chromium.launch({executablePath:edge,headless:true,args:['--no-first-run']});
  try {
    const page=await browser.newPage({viewport:{width:1510,height:920}});
    const faults=[];
    page.on('pageerror',e=>faults.push(e.message));
    page.on('requestfailed',r=>faults.push(r.url()+' '+r.failure()?.errorText));
    await page.goto(url+'/?session='+sid,{waitUntil:'domcontentloaded'});
    await page.waitForFunction(()=>document.querySelector('iframe').contentWindow.CircuitJS1,{},{timeout:18000});
    await page.waitForFunction(()=>document.querySelector('#out-sensor').options.length>3,{},{timeout:15000});
    const simTime=async limit=>page.waitForFunction(t=>document.querySelector('iframe').contentWindow.CircuitJS1.getTime()>t,limit,{timeout:22000});
    await simTime(.017);
    const dump=await page.evaluate(()=>{
      const sim=document.querySelector('iframe').contentWindow.CircuitJS1;
      return {text:sim.exportCircuit(),time:sim.getTime(),elements:sim.getElements().map(e=>({type:e.getType(),posts:e.getPostCount()}))};
    });
    console.log('Engine',JSON.stringify(dump));
    assert(dump.time>0 && dump.elements.some(e=>e.type==='CapacitorElm'));
    await page.getByRole('button',{name:'保存读数',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('#metrics').textContent.includes('已保存'),{},{timeout:12000});
    const first=await page.locator('#metrics').textContent();
    assert(first.includes('偏差'));
    fs.mkdirSync('.local/test-results/figures',{recursive:true});
    await page.screenshot({path:'.local/test-results/figures/workbench.png'});
    let boot=await (await page.request.get(url+'/api/bootstrap')).json();
    const headers={'X-Local-Token':boot.token};
    const read=async()=>await (await page.request.get(url+'/api/circuit?session='+sid)).json();
    const readSample=async()=>await (await page.request.get(url+'/api/circuit/sample?session='+sid)).json();
    const before=await read();
    const firstSamples=await readSample();
    const input=page.locator('#prompt');
    await input.fill('把当前画布电阻改成 20kΩ');
    await page.getByRole('button',{name:'执行任务',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('#task-status').textContent==='已完成',{},{timeout:15000});
    await page.waitForFunction(()=>document.querySelector('#circuit-status').textContent.includes('79.577'),{},{timeout:12000});
    const after=await read();
    assert.equal(after.parameters.r,20000);
    await simTime(.024);
    await page.getByRole('button',{name:'保存读数',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('#metrics').textContent.includes('已保存'),{},{timeout:12000});
    const second=await page.locator('#metrics').textContent();
    const secondSamples=await readSample();
    assert(firstSamples.points.length>100 && secondSamples.points.length>100);
    fs.writeFileSync('.local/test-results/rc-samples.json',JSON.stringify({r10k:firstSamples,r20k:secondSamples},null,2));
    for(const measurement of [first,second]){
      const m=measurement.match(/偏差 ([\d.]+)%/);
      assert(m && Number(m[1])<2,measurement);
    }
    await page.screenshot({path:'.local/test-results/figures/workbench-20k.png'});
    // Edit an actual viewport-native resistor via the simulator's text-import interface.
    const raw=await page.evaluate(async()=>{
      const sim=document.querySelector('iframe').contentWindow.CircuitJS1;
      const newDump=sim.exportCircuit().replace('r="20000"','r="30000"');
      await sim.importCircuit(newDump,false);
      return newDump;
    });
    assert(raw.includes('r="30000"'));
    await page.getByRole('button',{name:'同步画布',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('#circuit-status').textContent.includes('53.052'),{},{timeout:12000});
    const nativeEdited=await read();
    assert.equal(nativeEdited.parameters.r,30000);
    await page.getByRole('button',{name:'设置',exact:true}).click();
    await page.waitForURL(/settings/);
    assert.equal(await page.locator('input[name=key]').getAttribute('type'),'password');
    await page.getByRole('button',{name:'测试连接与工具调用',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('#settings-result').textContent.includes('API Key'),{},{timeout:10000});
    await page.screenshot({path:'.local/test-results/figures/settings.png'});
    const evidence={session:sid,before:before.theory,after:after.theory,nativeEdited:nativeEdited.theory,firstMeasurement:first,gainMeasurement:second,faults};
    fs.writeFileSync('.local/test-results/browser.json',JSON.stringify(evidence,null,2));
    console.log('Browser evidence',JSON.stringify(evidence));
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
