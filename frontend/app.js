import {renderEvidence,bindCitations} from "./evidence.js";
import {renderAnswer} from "./answer.js";
import {bindKnowledge} from "./knowledge.js";
const $ = id => document.getElementById(id);
const session = new URLSearchParams(location.search).get("session") || "lab";
let token = "", info, selected, taskId, pollTimer, circuitState, sim, importedSignature;
let elements = [], points = [], held = null, lastCapture = null, samplesFor = null;
let lastStep = -Infinity, lastDraw = 0, syncing = false, editTimer;
const statusNames={queued:"排队中",running:"执行中",approval:"等待审批",complete:"已完成",failed:"执行失败",cancelled:"已取消",interrupted:"执行中断"};

async function api(path, body) {
  const separator=path.includes("?")?"&":"?";
  const result=await fetch(path+separator+"session="+encodeURIComponent(session),body===undefined?{}:{
    method:"POST",keepalive:path==="/api/settings",headers:{"Content-Type":"application/json","X-Local-Token":token},body:JSON.stringify({...body,session})
  });
  const data=await result.json();
  if(!result.ok) throw new Error(data.error || "接口请求失败");
  return data;
}

let noticeTimer;
function notice(message) {
  $("notice").textContent=message;
  $("notice").hidden=false;
  clearTimeout(noticeTimer);
  noticeTimer=setTimeout(()=>$("notice").hidden=true,4000);
}

function guard(fn) {
  return async (...args)=>{try{await fn(...args);}catch(e){notice(e.message);}};
}

function node(tag,message,cls) {
  const e=document.createElement(tag);
  if(message!==undefined) e.textContent=message;
  if(cls) e.className=cls;
  return e;
}

const loadKnowledge=bindKnowledge({$,api,guard,node});

async function page(name,replace=false) {
  for(const el of document.querySelectorAll(".page")) el.hidden=el.id!==name;
  for(const button of document.querySelectorAll("[data-page]")) {
    button.classList.toggle("active",button.dataset.page===name);
  }
  if(replace) history.replaceState({}, "", (name==="settings"?"/settings":"/")+location.search);
  if(name==="settings") await loadSettings();
  if(name==="knowledge") await loadKnowledge();
}

async function loadFiles() {
  const result=await api("/api/files");
  selected=result.files;
  $("workspace").value=result.workspace;
  drawFiles();
}
function drawFiles() {
  const tree=$("file-tree");
  tree.replaceChildren();
  const q=$("file-filter").value.toLowerCase();
  let folder=null;
  for(const path of selected.filter(p=>p.toLowerCase().includes(q))) {
    const i=path.lastIndexOf("/");
    const dir=i<0?"工作区根目录":path.slice(0,i);
    if(dir!==folder) tree.append(node("div",dir,"folder"));
    folder=dir;
    const b=node("button",path.slice(i+1));
    b.title=path;
    b.onclick=guard(async ()=>{
      const file=await api("/api/file?path="+encodeURIComponent(path));
      $("file-name").textContent=file.path+" · "+file.size+" 字节";
      $("file-content").textContent=file.content;
      await page("files",true);
    });
    tree.append(b);
  }
}

const settings=$("settings-form"), keyInput=settings.elements.key, keyState=$("key-state");
let keyTimer, generation=0, pending=Promise.resolve(), dirty=false;
function renderKey(cfg) {
  keyState.textContent=cfg.key_error?"密钥读取失败，请重新输入或清除":
    cfg.has_key?"已在本机加密保存 · 留空沿用":"当前服务未保存密钥";
}
async function loadSettings() {
  const n=generation;
  await pending;
  const cfg=await api("/api/settings");
  if(n!==generation || dirty) return;
  for(const e of settings.elements) if(e.name && e.name in cfg) e.value=cfg[e.name];
  keyInput.value="";
  renderKey(cfg);
}
function persist(action) {
  clearTimeout(keyTimer);
  if(action==="auto" && !dirty) return pending;
  const fields=settings.elements;
  const data={provider:fields.provider.value,base_url:fields.base_url.value};
  if(action==="save") {
    Object.assign(data,Object.fromEntries(new FormData(settings)));
    for(const key of ["temperature","timeout","max_tokens","context_chars"]) data[key]=Number(data[key]);
  }
  if(action==="clear") {
    keyInput.value="";
    data.clear_key=true;
  } else data.key=keyInput.value;
  const n=++generation;
  dirty=false;
  keyState.textContent="正在保存…";
  const write=pending.then(()=>api("/api/settings",data));
  pending=write.then(cfg=>{
    if(n!==generation) return;
    if(document.activeElement!==keyInput || action!=="auto") keyInput.value="";
    renderKey(cfg);
  },err=>{
    if(n!==generation) return;
    dirty=!!keyInput.value;
    keyState.textContent="未保存 · "+err.message;
  });
  return write;
}
function flushKey() { persist("auto").catch(()=>{}); }
keyInput.addEventListener("input",()=>{
  ++generation;
  clearTimeout(keyTimer);
  dirty=!!keyInput.value;
  keyState.textContent=dirty?"停止输入后自动加密保存":"留空沿用，删除请点清除当前服务密钥";
  if(dirty) keyTimer=setTimeout(flushKey,1000);
});
keyInput.addEventListener("blur",()=>{
  if(dirty) flushKey();
  else keyInput.value="";
});
for(const el of [settings.elements.provider,settings.elements.base_url]) {
  el.addEventListener("input",()=>{
    ++generation;
    clearTimeout(keyTimer);
    dirty=false;
    keyInput.value="";
    keyState.textContent="保存配置后显示该服务的密钥状态";
  });
}
window.addEventListener("pagehide",flushKey);
document.addEventListener("visibilitychange",()=>{if(document.hidden) flushKey();});

function signature(dump) {
  if(dump.trimStart().startsWith("<cir ")){
    const xml=new DOMParser().parseFromString(dump,"application/xml");
    for(const e of xml.querySelectorAll("c,l")){
      e.removeAttribute("vd");
      e.removeAttribute("cur");
    }
    return new XMLSerializer().serializeToString(xml);
  }
  return dump.trim().split(/\r?\n/).slice(1).map(line=>{
    const a=line.trim().split(/\s+/);
    if(a[0]==="c" || a[0]==="l") return a.slice(0,7).join(" ");
    return a.join(" ");
  }).join("\n");
}

function describe() {
  const d=circuitState;
  const th=d.theory || {};
  const theory=th.cutoff_hz?(" · 理论截止 "+th.cutoff_hz.toFixed(3)+" Hz"):
    th.output_v!==undefined?(" · 理论输出 "+th.output_v.toPrecision(4)+" V"):"";
  $("circuit-status").textContent=(info.kinds[d.kind]||"导入电路")+" · 修订 "+d.revision+theory+
    (d.summary.warnings.length?" · 拓扑提示 "+d.summary.warnings.length:"");
  $("circuit-status").title=d.summary.warnings.join("\n");
}

function forgetCapture() {
  points=[];
  held=null;
  lastStep=-Infinity;
  lastCapture=null;
  samplesFor=null;
  $("freeze").textContent="冻结";
  $("metrics").textContent="";
}

function populateSensors() {
  if(!sim) return;
  elements=sim.getElements();
  const saved=[$("out-sensor").value,$("return-sensor").value,$("current-sensor").value];
  const output=$("out-sensor"), ref=$("return-sensor"), branch=$("current-sensor");
  output.replaceChildren();
  ref.replaceChildren(new Option("接地参考",""));
  branch.replaceChildren();
  const codeMap={ResistorElm:"电阻",CapacitorElm:"电容",VoltageElm:"电源",WireElm:"导线",ProbeElm:"探针",OpAmpElm:"运放",DiodeElm:"二极管",GroundElm:"接地",InductorElm:"电感",AmmeterElm:"电流表"};
  elements.forEach((e,i)=>{
    const type=e.getType(), count=e.getPostCount();
    const label="E"+(i+1)+" "+(codeMap[type]||type);
    for(let n=0;n<count;n++){
      const text=label+" · 端口 "+(n+1), value=i+":"+n;
      output.add(new Option(text,value));
      ref.add(new Option(text,value));
    }
    if(count>=2 && type!=="WireElm" && type!=="ProbeElm") branch.add(new Option(label,String(i)));
  });
  const wanted=circuitState.kind==="opamp"?[elements.findIndex(e=>e.getType()==="OpAmpElm")+":2","",String(elements.findIndex(e=>e.getType()==="ResistorElm"))]:
    circuitState.kind==="parallel"?["0:1","",String(elements.findIndex(e=>e.getType()==="ResistorElm"))]:
    ["2:0","","1"];
  [output,ref,branch].forEach((el,i)=>{
    const value=saved[i]||wanted[i];
    if([...el.options].some(o=>o.value===value)) el.value=value;
  });
}

function endpoint(value) {
  if(value==="") return 0;
  const [index,post]=value.split(":").map(Number);
  return elements[index]?.getVoltage(post) ?? 0;
}

function step(source) {
  const t=source.getTime();
  if(t<lastStep) {
    points=[];
    lastStep=-Infinity;
  }
  const increment=Math.max(.000002,Number($("time-range").value)/900);
  if(t-lastStep<increment || !elements.length) return;
  const e=elements[0];
  const input=e.getPostCount()>1?e.getVoltage(1)-e.getVoltage(0):0;
  const out=endpoint($("out-sensor").value)-endpoint($("return-sensor").value);
  const current=elements[Number($("current-sensor").value)]?.getCurrent() ?? 0;
  if([t,input,out,current].every(Number.isFinite)){
    lastStep=t;
    points.push([t,input,out,current]);
    if(points.length>1300) points.splice(0,100);
  }
}

function paintWave() {
  const canvas=$("wave"), w=canvas.clientWidth, h=canvas.clientHeight;
  if(!w||!h) return;
  const ratio=window.devicePixelRatio||1;
  if(canvas.width!==Math.round(w*ratio)||canvas.height!==Math.round(h*ratio)){
    canvas.width=Math.round(w*ratio);
    canvas.height=Math.round(h*ratio);
  }
  const ctx=canvas.getContext("2d");
  ctx.setTransform(ratio,0,0,ratio,0,0);
  ctx.clearRect(0,0,w,h);
  const series=held||points, windowS=Number($("time-range").value);
  const right=series.at(-1)?.[0]??windowS, left=right-windowS;
  const view=series.filter(p=>p[0]>=left);
  const span=Number($("volt-range").value)||Math.max(0.1,...view.map(p=>Math.max(Math.abs(p[1]),Math.abs(p[2]))))*1.04;
  const x0=51,y0=12,pw=Math.max(1,w-67),ph=h-36;
  const X=t=>x0+pw*(t-left)/windowS;
  const Y=v=>y0+ph*(1-v/span)/2;
  ctx.font="10px Consolas, monospace";
  ctx.fillStyle="#a3b7bd";
  for(let i=0;i<=4;i++){
    const x=x0+pw*i/4;
    const y=y0+ph*i/4;
    ctx.strokeStyle=i===2?"#415863":"#293e4a";
    ctx.beginPath();ctx.moveTo(x,y0);ctx.lineTo(x,y0+ph);ctx.moveTo(x0,y);ctx.lineTo(x0+pw,y);ctx.stroke();
    ctx.fillText((span*(1-i/2)).toFixed(2)+" V",6,y+3);
    ctx.fillText((windowS*1000*(i/4-1)).toFixed(1),x-10,h-8);
  }
  ctx.fillText("ms",w-15,h-8);
  ctx.save();ctx.beginPath();ctx.rect(x0,y0,pw,ph);ctx.clip();
  [[1,"#49dcba"],[2,"#72adff"]].forEach(([i,color])=>{
    ctx.strokeStyle=color;ctx.lineWidth=1.5;ctx.beginPath();
    view.forEach((p,j)=>{if(j) ctx.lineTo(X(p[0]),Y(p[i])); else ctx.moveTo(X(p[0]),Y(p[i]));});
    ctx.stroke();
  });
  ctx.restore();
  const last=series.at(-1);
  $("voltage").textContent=last?last[2].toFixed(4)+" V":"— V";
  $("current").textContent=last?(last[3]*1000).toFixed(3)+" mA":"— mA";
}

async function importState(value) {
  circuitState=value;
  describe();
  if(!sim) return;
  syncing=true;
  try {
    forgetCapture();
    await sim.importCircuit(value.dump,false);
    importedSignature=signature(sim.exportCircuit());
    for(const id of ["out-sensor","return-sensor","current-sensor"]) $(id).value="";
    populateSensors();
  } finally {
    syncing=false;
  }
}

async function saveCanvas(announce=false) {
  if(!sim||syncing) return;
  syncing=true;
  try {
    const dump=sim.exportCircuit();
    const sig=signature(dump);
    if(sig!==importedSignature){
      circuitState=await api("/api/circuit",{dump,revision:circuitState.revision});
      importedSignature=sig;
      describe();
      populateSensors();
    }
    if(announce) notice("画布已保存，修订 "+circuitState.revision);
  } finally {
    syncing=false;
  }
}
async function capture(announce=true) {
  if(announce) await saveCanvas();
  const raw=held||points;
  const active=raw.filter(p=>p[0]>=(raw.at(-1)?.[0]??0)-Number($("time-range").value));
  const steady=(circuitState.kind==="lowpass"||circuitState.kind==="highpass")?
    active[0]?.[0]>=5*(circuitState.theory?.tau_s||0):null;
  if(active.length<3) throw new Error("先运行仿真以取得有效采样");
  const sensors={output:$("out-sensor").value,reference:$("return-sensor").value,branch:$("current-sensor").value};
  const output=await api("/api/circuit/sample",{revision:circuitState.revision,points:active,sensors});
  lastCapture=output;
  samplesFor=circuitState.revision;
  const m=output.metrics;
  const th=circuitState.theory;
  let label="已保存 "+output.count+" 点 · 输出峰峰值 "+m.output_pp_v.toFixed(4)+" V";
  if(steady===false) label+=" · 暂态时窗，待稳定后再比较";
  if(steady!==false && m.gain!==null && th?.gain!==undefined && th.gain!==null){
    const expected=Math.abs(th.gain);
    label+=" · 幅值增益 "+m.gain.toFixed(4)+" · 理论 "+expected.toFixed(4)+" · 偏差 "+
      (Math.abs(m.gain-expected)/Math.max(expected,1e-12)*100).toFixed(2)+"%";
  }
  $("metrics").textContent=label;
  if(announce) notice("仿真采样已写入任务工作区");
  return output;
}

async function connectEngine() {
  if(!info.vendor_ready){
    $("engine-error").hidden=false;
    $("engine-error").textContent="CircuitJS 未安装，请运行 scripts/install_circuitjs.py";
    return;
  }
  const frame=$("sim-frame");
  const bind=guard(async ()=>{
    const engine=frame.contentWindow.CircuitJS1;
    if(!engine||sim) return;
    sim=engine;
    sim.onanalyze=()=>{
      if(syncing) return;
      forgetCapture();
      populateSensors();
      clearTimeout(editTimer);
      editTimer=setTimeout(guard(async ()=>saveCanvas()),350);
    };
    sim.ontimestep=step;
    sim.onupdate=()=>{
      if(performance.now()-lastDraw>60){
        lastDraw=performance.now();
        paintWave();
      }
    };
    await importState(circuitState);
    sim.setSimRunning(true);
  });
  frame.addEventListener("load",bind);
  frame.src="/vendor/circuitjs/circuitjs.html";
  const retry=setInterval(()=>{
    if(sim) clearInterval(retry);
    else bind();
  },300);
  setTimeout(()=>clearInterval(retry),15000);
}

async function refreshHistory() {
  const rows=await api("/api/tasks");
  const sel=$("history");
  sel.replaceChildren(new Option("选择历史任务",""));
  for(const r of [...rows].reverse()) sel.add(new Option(r.prompt.slice(0,30),r.id));
  if(taskId) sel.value=taskId;
  return rows;
}

function showTask(task) {
  $("task-status").textContent=statusNames[task.status]||task.status;
  const pane=$("task-pane");
  renderEvidence(pane,task);
  if(task.answer){
    const answer=renderAnswer(task.answer);
    bindCitations(answer,task);
    pane.append(answer);
  }
  const a=$("approval");
  a.replaceChildren();
  a.hidden=task.status!=="approval";
  if(!a.hidden){
    const event=[...task.events].reverse().find(e=>e.kind==="approval");
    if(event){
      const data=event.data;
      a.append(node("div","审批 "+data.tool));
      const pre=node("div",(data.args.path||data.args.output||data.args.action||"")+" "+(data.args.target||""));
      a.append(pre);
      const buttons=node("div",undefined,"inline");
      for(const [label,allow] of [["允许本次",true],["拒绝",false]]){
        const b=node("button",label,allow?"primary":"");
        b.onclick=guard(async ()=>{
          await api("/api/approval",{id:task.id,approval_id:data.approval_id,allow});
          a.hidden=true;
        });
        buttons.append(b);
      }
      a.append(buttons);
    }
  }
}

async function follow(id) {
  clearTimeout(pollTimer);
  taskId=id;
  const task=await api("/api/task?id="+encodeURIComponent(id));
  if(taskId!==id) return;
  showTask(task);
  const active=["queued","running","approval"].includes(task.status);
  $("submit-task").disabled=active;
  $("cancel-task").disabled=!active;
  if(active){
    pollTimer=setTimeout(guard(async ()=>follow(id)),850);
  } else{
    const fresh=await api("/api/circuit");
    if(fresh.revision!==circuitState.revision){
      await importState(fresh);
    }
    if(task.events.some(e=>e.kind==="tool_result" && ["edit_file","transfer_file","keil_report","eda_write"].includes(e.data.tool))) await loadFiles();
    await refreshHistory();
  }
}

for(const b of document.querySelectorAll("[data-page]")) b.onclick=guard(()=>page(b.dataset.page,true));
for(const b of document.querySelectorAll("[data-prompt]")) b.onclick=()=>{$("prompt").value=b.dataset.prompt;$("prompt").focus();};
$("file-filter").oninput=drawFiles;
$("refresh-files").onclick=guard(loadFiles);
$("workspace-form").onsubmit=guard(async e=>{e.preventDefault();await api("/api/workspace",{path:$("workspace").value});await loadFiles();notice("已切换工作区");});
$("load-circuit").onclick=guard(async ()=>importState(await api("/api/circuit/template",{kind:$("kind").value})));
$("save-circuit").onclick=guard(()=>saveCanvas(true));
$("reset").onclick=guard(async ()=>{await importState(circuitState);if(sim){sim.setSimRunning(true);$("run").textContent="暂停";}});
$("run").onclick=guard(()=>{if(sim){const running=!sim.isRunning();sim.setSimRunning(running);$("run").textContent=running?"暂停":"运行";}});
$("freeze").onclick=()=>{held=held?null:[...points];$("freeze").textContent=held?"继续":"冻结";paintWave();};
$("capture").onclick=guard(()=>capture());
for(const id of ["out-sensor","return-sensor","current-sensor"]) $(id).onchange=forgetCapture;
for(const id of ["time-range","volt-range"]) $(id).onchange=paintWave;
$("export-circuit").onclick=guard(async ()=>{
  if(!sim) throw new Error("仿真引擎未加载");
  await saveCanvas();
  const url=URL.createObjectURL(new Blob([sim.exportCircuit()],{type:"text/plain"}));
  const a=node("a");a.href=url;a.download="ElectroAgent-"+circuitState.revision+".txt";a.click();URL.revokeObjectURL(url);
});
$("import-circuit").onchange=guard(async e=>{
  const file=e.target.files[0];
  if(!file||file.size>100000) throw new Error("选择小于 100 KB 的 CircuitJS 文本");
  await importState(await api("/api/circuit",{dump:await file.text(),revision:circuitState.revision}));
  e.target.value="";
});
$("history").onchange=guard(e=>{if(e.target.value)return follow(e.target.value);});
$("cancel-task").onclick=guard(async ()=>{if(taskId) await api("/api/cancel",{id:taskId});});
$("ask").onsubmit=guard(async e=>{
  e.preventDefault();
  if(sim){
    await saveCanvas();
    if(points.length>=3 && (samplesFor!==circuitState.revision || /测量|仿真|示波器|电流表|电压表/.test($("prompt").value))) await capture(false);
  }
  const prompt=$("prompt").value.trim();
  const out=await api("/api/task",{prompt,mode:$("mode").value});
  $("prompt").value="";
  await follow(out.id);
});
$("image-form").onsubmit=guard(async e=>{
  e.preventDefault();
  const f=$("image-file").files[0];
  if(!f || f.size>2000000) throw new Error("选择小于 2 MB 的图片");
  const data=await new Promise((ok,fail)=>{const r=new FileReader();r.onload=()=>ok(r.result.split(",")[1]);r.onerror=fail;r.readAsDataURL(f);});
  $("image-result").textContent="正在分析图像";
  try{const result=await api("/api/image",{mime:f.type,data});$("image-result").textContent=result.answer;}
  catch(err){$("image-result").textContent=err.message;}
});
settings.onsubmit=guard(async e=>{
  e.preventDefault();
  await persist("save");
  $("settings-result").textContent="配置已保存在本机。";
});
$("clear-key").onclick=guard(async ()=>{
  await persist("clear");
  $("settings-result").textContent="当前服务的本机密钥已清除。";
});
$("test-api").onclick=guard(async ()=>{
  await persist("save");
  $("settings-result").textContent="正在测试所保存的配置…";
  try {const r=await api("/api/settings/test",{});$("settings-result").textContent=r.model+" 连接成功 · "+(r.tool_call?"工具调用检查通过":"未返回预期工具调用");}
  catch(e){$("settings-result").textContent=e.message;}
});
window.addEventListener("resize",paintWave);

await guard(async ()=>{
  info=await api("/api/bootstrap");
  token=info.token;
  $("app-version").textContent=document.querySelector(".top-status span").textContent="V"+info.version;
  circuitState=await api("/api/circuit");
  for(const [id,label] of Object.entries(info.kinds)) $("kind").add(new Option(label,id));
  describe();
  await page(location.pathname==="/settings"?"settings":"lab");
  await Promise.all([loadFiles(),refreshHistory(),connectEngine()]);
})();
