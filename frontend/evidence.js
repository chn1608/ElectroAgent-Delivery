import {renderAnswer} from "./answer.js";
// Only task events are evidence. Never infer a completed operation from answer text.
const roles={
  knowledge:"按关键词、型号与资料范围检索本地知识库",
  load_match:"按戴维南等效和最大功率传输定理核对负载",
  calculate:"按电路公式计算并校验 SI 参数",
  circuit_build:"生成电路并解析连接关系，计算理论值",
  circuit_read:"回读画布，核对修订、元件与节点",
  circuit_measurement:"读取当前修订已保存的浏览器波形样本",
  list_files:"枚举工作区内可访问的工程文件",
  read_file:"提取文件内容与行号",
  search_files:"定位关键词所在的文件和行号",
  edit_file:"按审批范围写入文件并生成差异",
  transfer_file:"复制或移动文件，核对目标路径",
  keil_analyze:"解析 Keil 工程、引脚配置与初始化代码",
  keil_build:"调用 μVision 构建指定目标并核对日志",
  keil_report:"整理芯片配置、引脚与初始化证据并生成报告",
  interface_check:"逐引脚比对 IOC 配置与硬件映射",
  tool_status:"检查本机工具的安装路径",
  eda_query:"通过嘉立创 EDA CLI 查询状态或工程数据",
  eda_write:"通过嘉立创 EDA CLI 创建图纸或导出文件"
};
const formulas={
  series:["串联电阻 · 同一支路电流相等","R = R₁ + R₂ + …"],
  parallel:["并联电阻 · 各支路电压相等","1/R = 1/R₁ + 1/R₂ + …"],
  ohm:["欧姆定律","I = U/R","V Ω"], voltage:["欧姆定律","U = RI","A Ω"],
  power:["直流电功率","P = UI","V A"],
  divider:["空载分压定律","Uout = Uin × R₂/(R₁ + R₂)","V Ω Ω"],
  current_split:["基尔霍夫电流定律与并联分流","I₁ = I × R₂/(R₁ + R₂)","A Ω Ω"],
  tau:["一阶 RC 阶跃响应","τ = RC","Ω F"],
  cutoff:["一阶 RC 网络的 −3 dB 截止条件","fc = 1/(2πRC)","Ω F"],
  inverting:["理想运放 · 线性负反馈","Av = −Rf/Rin","Ω Ω"],
  noninverting:["理想运放 · 线性负反馈","Av = 1 + Rf/Rg","Ω Ω"]
};
const networks={
  lowpass:["RC 低通 · 电容两端取样","fc = 1/(2πRC)，|H| = 1/√(1 + (f/fc)²)"],
  highpass:["RC 高通 · 电阻两端取样","fc = 1/(2πRC)，|H| = (f/fc)/√(1 + (f/fc)²)"],
  step:["RC 充电 · 零初值阶跃","Uc(t) = Uin(1 − exp(−t/RC))"],
  opamp:formulas.inverting,divider:formulas.divider,series:formulas.series,parallel:formulas.parallel,
  rectifier:["半波整流","二极管单向导电，正向压降取决于模型和电流"]
};
const fieldNames={cutoff_hz:"截止频率 Hz",tau_s:"时间常数 s",frequency_hz:"频率 Hz",gain:"幅值比",
  phase_deg:"理论相位 °",at_tau_v:"一倍时间常数时 V",eq_ohm:"等效电阻 Ω",current_a:"电流 A",
  output_v:"输出 V",ideal_output_peak_v:"理想输出峰值 V",input_peak_v:"输入峰值 V",rails_v:"供电轨 V",
  input_pp_v:"输入峰峰值 V",output_pp_v:"输出峰峰值 V",output_last_v:"末次电压 V",current_last_a:"末次电流 A",
  output:"输出端",reference:"参考端",branch:"支路",query:"检索词",operation:"运算",values:"输入",path:"路径",target:"目标",
  hardware:"映射",project:"工程",action:"操作",model:"型号",series:"系列",category:"分类",keyword:"关键词",
  r:"R / Ω",r2:"R₂ / Ω",c:"C / F",f:"f / Hz",v:"U / V",kind:"类型",start:"起始行",end:"结束行",destination:"目标路径"};
const num=x=>typeof x==="number"?String(Number(x.toPrecision(9))):String(x);
const clip=(text,n=200)=>text.length>n?text.slice(0,n)+"…":text;
function circuitValues(result){
  const relevant={lowpass:"rcfv",highpass:"rcfv",step:"rcv",rectifier:"rfv",opamp:"rfv",
    divider:"rv",series:"rv",parallel:"rv"};
  const kind=result.kind;
  const selected=Object.entries(result.parameters||{}).filter(([k])=>
    k==="r2"?["divider","series","parallel","opamp"].includes(kind):relevant[kind]?.includes(k));
  return fields(Object.fromEntries(selected));
}
function fields(obj){
  return Object.entries(obj||{}).filter(([,v])=>v!=null).map(([k,v])=>{
    const text=k==="content"?"正文 "+String(v).length+" 字":Array.isArray(v)?v.map(num).join(", "):
      typeof v==="object"?fields(v):num(v);
    if(["r","r2","v","f","c"].includes(k)&&typeof v==="number"){
      const [unit,scale]=k==="c"&&v<.000001?["nF",1e9]:k==="c"&&v<.001?["µF",1e6]:
        k==="f"&&v>=1000?["kHz",.001]:k.startsWith("r")&&v>=1000?["kΩ",.001]:
        [({r:"Ω",r2:"Ω",v:"V",c:"F",f:"Hz"})[k],1];
      return (k==="r2"?"R₂":k.toUpperCase())+" = "+num(v*scale)+" "+unit;
    }
    if(fieldNames[k]?.includes(" ")&&typeof v==="number"){
      const [title,unit]=fieldNames[k].split(" ");
      return title+" "+text+" "+unit;
    }
    if(k==="values")return "SI 数值 "+text;
    return (k==="parameters"?"电路参数":fieldNames[k]||k)+" "+(text||"（空）");
  }).join(" · ");
}
function add(parent,tag,text,cls=""){
  const e=document.createElement(tag);
  if(text!=null)e.textContent=text;
  e.className=cls;
  parent.append(e);
  return e;
}
function fact(parent,label,value,cls=""){
  if(value===undefined||value===null||value==="")return;
  const row=add(parent,"div",null,"proof-fact "+cls);
  add(row,"b",label);add(row,"span",value);
}
function fold(parent,title,open=false){
  const d=add(parent,"details");
  add(d,"summary",title);d.open=open;
  return d;
}
// Older local databases record sequential calls without a call number.
function callsFor(events){
  const calls=[];
  for(const {kind,data,ts} of events){
    if(kind==="tool_start") calls.push({name:data.tool,id:data.call,start:ts,args:data.args});
    if(kind==="tool_result"||kind==="tool_blocked"){
      let call=kind==="tool_result"&&calls.find(c=>!c.reply&&c.name===data.tool&&c.id===data.call);
      if(!call){call={name:data.tool,id:data.call};calls.push(call);}
      call.reply=data;call.end=ts;
    }
  }
  return calls;
}
function sourceLink(parent,href,label){
  if(!href)return;
  try {
    const u=new URL(href,location.href);
    const local=u.origin===location.origin&&u.pathname==="/api/knowledge/original"&&u.searchParams.has("id");
    if(!local&&(u.protocol!=="https:"||u.username||u.password))return;
    const a=add(parent,"a",label);
    a.href=u.href;a.target="_blank";a.rel="noopener noreferrer";
  } catch { /* Unusable locations remain visible in the raw receipt. */ }
}
function excerpt(text){
  return text.replace(/\*\*|^\s*[-#]+\s+|〔[^〕]+〕/g,"").replace(/\[([^\]]+)\]\(https?:\/\/[^)]+\)/g,"$1").trim();
}
function source(parent,card,cited,wide,answer){

  const el=add(parent,"article",null,"proof-source");
  const catalog=card.status==="bibliographic"||card.kind==="教材目录";
  const heading=add(el,"div",null,"proof-meta");
  add(heading,"span",card.id+" · "+(catalog?"仅书目":cited?"回答标注":"检索命中"),catalog?"proof-warning":"");
  sourceLink(heading,card.preview||card.url,card.preview?"查看原页 ↗":catalog?"查看书目 ↗":"来源链接 ↗");
  add(el,"strong",card.title||card.topic);
  if(catalog)add(el,"div","仅可核对出版信息，未读取教材正文。","proof-warning");
  if(card.snippet){
    const body=wide?card.snippet:clip(card.snippet,125);
    add(el,"p",(catalog?"目录说明":card.status==="curated"?"知识摘记":"索引片段")+" · "+body);
  }
  el.dataset.card=card.id;
  if(card.url?.startsWith("本地工作区/"))fact(el,"路径",card.url);
  if(wide&&cited&&answer){
    const before=answer.split("〔"+card.id+"〕")[0];
    const sentence=before.split(/[。！？；\n]/).map(excerpt).filter(Boolean).at(-1);
    if(sentence)fact(el,"对应回答",clip(sentence,190));
  }
  if(card.formula&&!catalog)fact(el,"公式",card.formula,"proof-formula");
  const name=card.source_title?"《"+card.source_title+"》":"缺少文献标题";
  fact(el,card.kind||"来源",name);
  fact(el,"版本",[card.publisher,card.version].filter(Boolean).join(" · "));
  fact(el,"定位",card.locator||"未记录章节或页码");
  if(card.models?.length)fact(el,"适用",card.models.join("、"));
}
function describe(parent,name,r,wide,cited,answer){
  if(r==null)return;
  const show=(...a)=>fact(parent,...a);
  const principle=pair=>{if(pair){show("原理",pair[0]);show("公式",pair[1],"proof-formula");}};
  if(name==="knowledge"){
    if(!r.length){show("检索结果","未命中资料，不能据此确认出处。","proof-warning");return;}
    const ordered=[...r].sort((a,b)=>Number(cited.has(b.id))-Number(cited.has(a.id)));
    const list=add(parent,"div",null,"proof-sources");
    const shown=wide?ordered.length:1;
    for(const card of ordered.slice(0,shown))source(list,card,cited.has(card.id),wide,answer);
    if(ordered.length>shown){
      const rest=fold(parent,"其余 "+(ordered.length-shown)+" 条检索结果");
      for(const card of ordered.slice(shown))source(rest,card,cited.has(card.id),true,answer);
    }
  }else if(name==="load_match"){
    show("分压网络",num(r.source_v)+" V · 上臂 "+num(r.upper_ohm)+" Ω · 下臂 "+num(r.lower_ohm)+" Ω");
    show("戴维南等效","Uth = Us × R下/(R上 + R下) = "+num(r.open_v)+" V，Rth = R上 ∥ R下 = "+num(r.thevenin_ohm)+" Ω");
    show("功率上限","Pmax = Uth²/(4Rth) = "+num(r.max_w*1000)+" mW"+(r.optimum_ohm===null?"，零输入无唯一最优负载":"，RL = Rth"));
    show("负载复算","UL = Uth × RL/(Rth + RL)，PL = UL²/RL");
    for(const row of r.rows)show(num(row.ohm)+" Ω",num(row.volts)+" V · "+num(row.watts*1000)+" mW");
  }else if(name==="calculate"){
    const pair=formulas[r.operation];
    principle(pair);
    const units=pair?.[2]?.split(" ");
    show("代入",r.inputs.map((x,i)=>num(x)+" "+(units?.[i]||"Ω")).join("，"));
    show("结果",num(r.value)+" "+r.unit,"proof-formula");
  }else if(["circuit_build","circuit_read"].includes(name)){
    show("画布","修订 "+r.revision+" · "+r.summary.elements.length+" 个元件记录 · "+r.summary.node_count+" 个节点");
    show("参数",circuitValues(r));
    principle(networks[r.kind]);
    show("理论值",fields(r.theory).replace("幅值比",r.kind==="opamp"?"闭环增益":"幅值比"));
    show("拓扑提示",r.summary.warnings.join("，"),"proof-warning");
  }else if(name==="circuit_measurement"){
    show("仿真",r.source+" · 修订 "+r.revision+" · "+r.count+" 点");
    show("测点",fields(r.sensors));
    show("读数",fields(r.metrics));show("算法","幅值比 = 输出峰峰值 / 输入峰峰值");
  }else if(name==="keil_analyze"){
    show("工程",r.project+" · "+r.targets.map(t=>t.name+" / "+t.mcu).join("，"));
    for(const p of r.pins.slice(0,wide?30:4))show(p.pin,p.signal+" · "+p.source+":"+p.line);
  }else if(name==="interface_check"){
    for(const row of r.rows.slice(0,wide?30:6))show(row.pin,[row.verdict,row.software?.signal,row.software?.source&&row.software.source+":"+row.software.line,fields(row.hardware),row.hardware_source].filter(Boolean).join(" · "),row.verdict==="冲突"?"proof-warning":"");
  }else if(name==="keil_build"){
    show("构建",r.target+" · 退出码 "+r.exit_code);show("产物",r.artifacts?.join("、"));show("日志",r.log?.slice(-330));
  }else if(name==="read_file"){
    show("文件",r.path+" · 起始行 "+r.first);show("摘录",clip(r.content,wide?700:140));
  }else if(["edit_file","keil_report","transfer_file"].includes(name)){
    show("文件",r.destination||r.path);show("SHA-256",r.sha256);show("差异",r.diff&&clip(r.diff,260));
  }else if(name==="list_files"||name==="search_files"){
    show("结果",r.length+" 条记录");
    for(const row of r.slice(0,wide?16:3))show("定位",typeof row==="string"?row:row.path+(row.line?":"+row.line:"")+" "+(row.text||""));
  }else if(name==="tool_status"){
    for(const [key,v] of Object.entries(r))show(key,v||"未检测到");
  }else if(name==="eda_write"&&r.action==="export"){
    for(const [key,val] of Object.entries(r.result)){
      if(key==="drc"&&Array.isArray(val.issues)){
        show("严格 DRC",(val.passed?"通过":"未通过")+" · "+val.count+" 条记录",val.passed?"":"proof-warning");
        for(const issue of val.issues)show(issue.rule,issue.type+" · "+JSON.stringify(issue.objects),"proof-warning");
        continue;
      }
      const failed=val.error||val.passed===false;
      show(key,val.error||val.path||(val.passed===false?"未通过":val.passed===true?"通过":clip(JSON.stringify(val))),failed?"proof-warning":"");
    }
  }else show("返回",clip(JSON.stringify(r.result??r),wide?650:180));
}

function build(task,wide){
  const root=document.createElement("section");
  root.className="proof"+(wide?" proof-wide":"");
  const events=task.events;
  const calls=callsFor(events);
  const summary=events.findLast(e=>e.kind==="evidence")?.data||{};
  const plan=events.find(e=>e.kind==="plan")?.data.expected||events.find(e=>e.kind==="selected")?.data.tools||[];
  const active=["queued","running","approval"].includes(task.status);
  const missing=new Set([...plan,...(summary.unconfirmed||[])].filter(name=>!calls.some(c=>c.name===name)));
  const head=add(root,"div",null,"proof-head");
  add(head,"strong",active?"任务计划与进度":"依据与执行记录");
  if(!wide){
    const b=add(head,"button","放大核验","compact");
    b.type="button";b.onclick=()=>openProof(task);
  }
  const done=calls.filter(c=>c.reply&&c.reply.executed!==false);
  add(root,"div",(task.mode==="model"?"模型工具调用":"离线实验")+" · "+done.length+" 条工具回执 · "+task.created.slice(0,19).replace("T"," "),"proof-time");
  if(wide){
    fact(root,"任务",task.prompt);
    if(task.mode==="model"&&task.answer){
      fold(root,"展开完整回答").append(renderAnswer(task.answer));
    }
  }
  if(plan.length&&(active||wide))fact(root,"计划",plan.join(" → "));
  if(!active&&!calls.length)add(root,"p","本轮没有工具调用记录。回答中的事实和出处需另行核对。","proof-warning");
  if(active&&!calls.length&&!plan.length)add(root,"p","正在分析任务，尚未收到工具请求。");
  if(summary.unmatched?.length)fact(root,"未核实","以下编号未匹配本轮资料 · "+summary.unmatched.join("、"),"proof-warning");
  const cited=new Set(summary.cited||[]);
  if(task.mode==="local"){
    for(const c of calls)if(c.name==="knowledge")
      for(const card of c.reply?.result||[])if(task.answer?.includes("〔"+card.id+"〕"))cited.add(card.id);
  }
  if(task.mode==="model"&&!active&&calls.some(c=>c.name==="knowledge"&&c.reply?.result?.length)&&!cited.size)
    add(root,"p","回答未标注可匹配的卡片编号。下方只列检索结果。","proof-warning");
  for(const [i,c] of calls.entries()){
    const block=add(root,"section",null,"proof-call");
    const row=add(block,"div",null,"proof-meta");
    const d=c.reply;
    const state=!d?(active?(task.status==="approval"?"等待审批":"等待回执"):"缺少回执"):
      d.executed===false?"未执行":!d.ok?"失败":d.result?.partial?"部分完成":
      c.name==="knowledge"?"命中 "+d.result.length+" 条":"已返回";
    add(row,"code",String(i+1).padStart(2,"0")+"  "+c.name);
    add(row,"span",state+(d?.elapsed_ms!=null?" · "+d.elapsed_ms+" ms":""),d?.ok&&!d.result?.partial?"":"proof-warning");
    if(Object.hasOwn(roles,c.name))add(block,"div",roles[c.name],"proof-role");
    if(c.name==="knowledge"&&d?.ok&&d.result.length&&wide)
      add(block,"p","“回答标注”表示编号与检索结果相符。知识摘记和原文可对照核查。","proof-time");
    if(c.args!=null)fact(block,"输入",clip(fields(c.args),wide?700:150)||"无显式参数");
    if(d?.error)fact(block,"原因",d.error,"proof-warning");
    if(d?.result!=null)describe(block,c.name,d.result,wide,cited,task.mode==="model"?task.answer:"");
    const info=[(c.end||c.start)?.slice(11,23),d?.elapsed_ms!=null?d.elapsed_ms+" ms":""].filter(Boolean);
    const raw=fold(block,"原始记录 · "+info.join(" · "));
    add(raw,"pre",JSON.stringify(c,null,2));
  }
  for(const name of missing)fact(root,active?"待调用":"未调用",name+" · "+(Object.hasOwn(roles,name)?roles[name]:"缺少工具记录"),"proof-warning");
  if(!active&&task.mode==="model"&&!calls.some(c=>c.name==="knowledge")&&calls.length)
    add(root,"p","本轮没有知识库检索记录，不能确认回答中的文献出处。","proof-time");
  if(wide){
    const log=fold(root,"完整事件 · "+task.id);
    add(log,"pre",JSON.stringify(events,null,2));
  }
  return root;
}
let dialog;
function openProof(task,card){
  dialog=document.createElement("dialog");
  dialog.className="proof-dialog";
  dialog.setAttribute("aria-label","任务依据与执行记录");
  const bar=add(dialog,"div",null,"proof-bar");
  add(bar,"strong","ElectroAgent  /  任务核验");
  add(bar,"button","关闭").onclick=()=>dialog.close();
  add(dialog,"div",null,"proof-content").append(build(task,true));
  dialog.dataset.task=task.id;
  dialog.addEventListener("close",e=>e.target.remove(),{once:true});
  document.body.append(dialog);
  dialog.showModal();
  if(card){
    const target=[...dialog.querySelectorAll("[data-card]")].find(item=>item.dataset.card===card);
    if(target){
      target.classList.add("proof-selected");
      target.scrollIntoView({block:"center"});
    }
  }
}
function update(parent,task,wide){
  const old=parent.querySelector(".proof");
  const current=build(task,wide);
  const opened=new Set([...(old?.querySelectorAll("details[open]")||[])].map(d=>d.firstChild.textContent));
  for(const d of current.querySelectorAll("details"))d.open=opened.has(d.firstChild.textContent);
  if(old)old.replaceWith(current);else parent.append(current);
}
export function renderEvidence(pane,task){
  const prior=pane.dataset.task===task.id?pane.querySelector(".proof"):null;
  pane.dataset.task=task.id;
  pane.replaceChildren();
  if(!prior)pane.scrollTop=0;
  add(pane,"div",task.prompt,"task-prompt");
  if(prior)pane.append(prior);
  update(pane,task,false);
  if(dialog?.open&&dialog.dataset.task===task.id)update(dialog.querySelector(".proof-content"),task,true);
  const progress=task.events.findLast(e=>e.kind==="progress")?.data;
  if(["queued","running"].includes(task.status)&&progress)add(pane,"p","第 "+progress.round+" 轮 · "+progress.message,"task-progress");
}


// Link only identifiers that can be resolved in this task's receipts.
export function bindCitations(answer,task){
  const cards=new Set(task.events.filter(e=>e.kind==="tool_result"&&e.data.tool==="knowledge"&&e.data.ok)
    .flatMap(e=>e.data.result.map(r=>r.id)));
  if(!cards.size)return;
  const walker=document.createTreeWalker(answer,NodeFilter.SHOW_TEXT);
  const nodes=[];
  while(walker.nextNode())if(!walker.currentNode.parentElement.closest("a,pre,code"))nodes.push(walker.currentNode);
  for(const text of nodes){
    const fragment=document.createDocumentFragment();
    let from=0;
    for(const match of text.data.matchAll(/〔([^〔〕\s]{1,100})〕/g)){
      if(!cards.has(match[1]))continue;
      fragment.append(text.data.slice(from,match.index));
      const b=add(fragment,"button",match[0],"proof-ref");
      b.type="button";b.title="查看本轮来源与返回记录";
      b.onclick=()=>openProof(task,match[1]);
      from=match.index+match[0].length;
    }
    if(from){fragment.append(text.data.slice(from));text.replaceWith(fragment);}
  }
}
