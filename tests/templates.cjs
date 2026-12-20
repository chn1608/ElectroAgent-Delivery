require('fs').mkdirSync('.local/test-results/figures',{recursive:true});
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {chromium}=require(process.env.EA_PLAYWRIGHT||'playwright');
const url=process.env.EA_URL||'http://127.0.0.1:8765';
const edge=process.env.EA_EDGE||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
(async()=>{
  const browser=await chromium.launch({executablePath:edge,headless:true});
  try{
    const page=await browser.newPage({viewport:{width:1330,height:870}});
    await page.goto(url+'/?session=templates-'+Date.now());
    await page.waitForFunction(()=>document.querySelector('#out-sensor').options.length>5,{},{timeout:18000});
    const res=[];
    const expected={divider:'ResistorElm',series:'ResistorElm',parallel:'WireElm',step:'CapacitorElm',
                    highpass:'CapacitorElm',rectifier:'DiodeElm',opamp:'OpAmpElm'};
    for(const kind of ['divider','series','parallel','step','highpass','rectifier','opamp']){
      await page.selectOption('#kind',kind);
      await page.locator('#load-circuit').click();
      const observation=await page.waitForFunction(({type,kind})=>{
        const f=document.querySelector('iframe').contentWindow.CircuitJS1;
        if(!f||f.getTime()<=.008) return false;
        const e=f.getElements();
        return e.some(p=>p.getType()===type)&&
          ((kind!=='step'&&kind!=='highpass')||e[kind==='step'?2:1]?.getType()==='CapacitorElm')&&
          (kind!=='parallel'||e.filter(p=>p.getType()==='WireElm').length===4)&&(kind!=='divider'&&kind!=='series'||e.length===5);
      },{type:expected[kind],kind},{timeout:12000}).then(()=>page.evaluate(()=>{
        const f=document.querySelector('iframe').contentWindow.CircuitJS1;
        return {time:f.getTime(),elements:f.getElements().map(e=>({kind:e.getType(),ports:Array.from({length:e.getPostCount()},(_,i)=>e.getVoltage(i)),i:e.getCurrent()}))};
      }));
      assert(observation.elements.every(e=>e.ports.every(Number.isFinite) && Number.isFinite(e.i)));
      const captured=await page.locator('#circuit-status').textContent();
      res.push({kind,captured,...observation});
      if(kind==='opamp') await page.screenshot({path:'.local/test-results/figures/opamp.png'});
      console.log(kind,JSON.stringify(observation).slice(0,540));
    }
    fs.writeFileSync('.local/test-results/templates-browser.json',JSON.stringify(res,null,2));
  } finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
