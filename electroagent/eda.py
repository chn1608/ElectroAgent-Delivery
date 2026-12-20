import json
import re
from uuid import uuid4
from .embedded import run,detect
from .workspace import atomic

SCRIPTS={
 "probe":"""return {version:eda.sys_Environment.getEditorCurrentVersion(),
                  activeProject:Boolean(await eda.dmt_Project.getCurrentProjectInfo())};""",
 "read":"""const p=await eda.dmt_Project.getCurrentProjectInfo();
            if(!p) throw new Error('请打开并选中原理图文档');
            const components=await eda.sch_PrimitiveComponent.getAll();
            const wires=await eda.sch_PrimitiveWire.getAll();
            return {name:p.friendlyName||p.name||null,uuid:p.uuid,
                    components:components.slice(0,100).map(c=>({id:c.getState_PrimitiveId(),
                       ref:c.getState_Designator(),type:c.getState_ComponentType()})),
                    wires:wires.slice(0,200).map(w=>({id:w.getState_PrimitiveId(),net:w.getState_Net()})),
                    component_count:components.length,wire_count:wires.length};""",
 "library":"""let rows;
               for(let attempt=0;;attempt++){
                 try { rows=await eda.lib_Device.search(input.keyword); break; }
                 catch(e){
                   if(attempt>=1 || !(e instanceof TypeError)) throw e;
                   await new Promise(resolve=>setTimeout(resolve,600));
                 }
               }
               return rows.slice(0,12).map(c=>({name:c.name,uuid:c.uuid,libraryUuid:c.libraryUuid,lcsc:c.supplierId}));""",
 "generate":"""const id=await eda.dmt_Project.createProject(input.label,input.slug);
                if(!id||!await eda.dmt_Project.openProject(id)) throw new Error('无法创建并打开独立项目');
                await eda.dmt_Project.waitForReady(id,12000);
                const p=await eda.dmt_Project.getCurrentProjectInfo();
                let page;
                for(let attempt=0;attempt<25&&!page;attempt++){
                  const boards=await eda.dmt_Board.getAllBoardsInfo();
                  page=boards.find(b=>b.parentProjectUuid===id&&b.schematic?.page?.length)?.schematic.page[0].uuid;
                  if(!page) await new Promise(resolve=>setTimeout(resolve,240));
                }
                if(!page) throw new Error('新建工程的原理图页未同步');
                const tab=await eda.dmt_EditorControl.openDocument(page);
                if(!await eda.dmt_Schematic.getCurrentSchematicPageInfo()){
                  for(let i=0;i<20;i++){
                    await new Promise(resolve=>setTimeout(resolve,150));
                    if(await eda.dmt_Schematic.getCurrentSchematicPageInfo()) break;
                  }
                }
                const active=await eda.dmt_Schematic.getCurrentSchematicPageInfo();
                if(active?.uuid!==page) throw new Error('原理图图页未就绪，当前 '+String(active?.uuid)+'；打开返回 '+String(tab));
                const ensurePage=async()=>{
                  if((await eda.dmt_Project.getCurrentProjectInfo())?.uuid!==id ||
                     (await eda.dmt_Schematic.getCurrentSchematicPageInfo())?.uuid!==page)
                    throw new Error('活动工程或图页已切换');
                };
                await ensurePage();
                // The page UUID can become active before its initial sheet has loaded.
                let initialized=false;
                for(let i=0;i<40;i++){
                  if((await eda.sch_PrimitiveComponent.getAll()).some(c=>c?.getState_ComponentType()==='sheet')){
                    initialized=true;
                    break;
                  }
                  await new Promise(resolve=>setTimeout(resolve,200));
                }
                if(!initialized) throw new Error('新图页底图尚未加载');
                await new Promise(resolve=>setTimeout(resolve,700));
                const parts=[];
                for(const [keyword,model,code,ref,x,y] of [
                    ['0603WAF1001T5E','0603WAF1001T5E','C21190','R1',320,440],
                    ['0603WAF1001T5E','0603WAF1001T5E','C21190','R2',470,440],
                    ['C124375','B-2100S02P-A110','C124375','J1',180,345]]){
                  const devices=await eda.lib_Device.search(keyword);
                  const d=devices.find(e=>e.name===model && e.supplierId===code);
                  if(!d) throw new Error('器件库未返回确认型号');
                  await ensurePage();
                  const c=await eda.sch_PrimitiveComponent.create(d,x,y,undefined,0,false,true,true);
                  if(!c) throw new Error('放置器件失败');
                  const primitiveId=c.getState_PrimitiveId();
                  let placed;
                  for(let i=0;i<30&&!placed;i++){
                    await new Promise(resolve=>setTimeout(resolve,150));
                    placed=await eda.sch_PrimitiveComponent.get(primitiveId);
                  }
                  if(!placed) throw new Error('图页未回读到 '+ref);
                  await ensurePage();
                  const props=placed.getState_OtherProperty();
                  await eda.sch_PrimitiveComponent.modify(primitiveId,{designator:ref,otherProperty:props});
                  let pins=[];
                  for(let i=0;i<25&&pins.length!==2;i++){
                    try { pins=await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(primitiveId)||[]; } catch(e) {}
                    if(pins.length!==2) await new Promise(resolve=>setTimeout(resolve,180));
                  }
                  if(pins.length!==2) throw new Error('器件引脚数据不完整');
                  const ordered=['1','2'].map(n=>pins.find(p=>String(p.pinNumber)===n));
                  if(!ordered.every(p=>p&&Number.isFinite(p.x)&&Number.isFinite(p.y)))
                    throw new Error('无法确认 '+ref+' 引脚编号及位置');
                  parts.push({ref,code,pins:ordered.map(p=>[p.x,p.y])});
                }
                await ensurePage();
                const [a,b,j]=parts;
                const [plus,minus]=j.pins;
                const left=plus[0]-40,right=b.pins[1][0]+50,base=minus[1]-65;
                if(plus[1]<=minus[1]||plus[0]!==minus[0]||a.pins[1][1]!==b.pins[0][1]||
                   a.pins[0][0]>=a.pins[1][0]||b.pins[0][0]>=b.pins[1][0])
                  throw new Error('元件朝向与分压布线模板不符');
                for(const [pts,name] of [
                  [[...plus,left,plus[1],left,a.pins[0][1],...a.pins[0]],'VIN'],
                  [[...a.pins[1],...b.pins[0]],'MID'],
                  [[...minus,left,minus[1],left,base,right,base,right,b.pins[1][1],...b.pins[1]],'GND']]){
                  await ensurePage();
                  if(!await eda.sch_PrimitiveWire.create(pts,name)) throw new Error('导线创建失败');
                }
                await ensurePage();
                await eda.sch_Document.save();
                const wires=await eda.sch_PrimitiveWire.getAll();
                return {project:id,page,parts,wires:wires.map(w=>w.getState_Net())};""",
 "export_netlist":"""const f=await eda.sch_ManufactureData.getNetlistFile('ElectroAgent','Protel2');
                      if(!f) throw new Error('原理图网表不可用');
                      return {text:await f.text()};""",
 "export_bom":"""const f=await eda.sch_ManufactureData.getBomFile('ElectroAgent','csv');
                  if(!f) throw new Error('BOM 不可用');
                  return {text:await f.text()};""",
 "export_drc":"""const passed=await eda.sch_Drc.check(true,false,false);
                 const issues=await eda.sch_Drc.check(true,false,true);
                 if(typeof passed!=='boolean'||!Array.isArray(issues)) throw new Error('DRC 返回格式异常');
                 const wires=new Map((await eda.sch_PrimitiveWire.getAll()).map(w=>[w.getState_PrimitiveId(),w]));
                 return {passed:passed&&issues.length===0,strict:passed,count:issues.length,
                   issues:issues.slice(0,20).map(i=>({rule:i.rule,type:i.type,
                     objects:(i.primitives||[]).map(p=>({name:p.name,id:p.primitiveId,sheet:p.sheet,
                       net:wires.get(p.primitiveId)?.getState_Net(),line:wires.get(p.primitiveId)?.getState_Line()}))}))};"""

}

def call(ws, config, action="status", keyword=""):
    e=detect(config)["eda"]
    if not e:
        raise ValueError("未配置嘉立创 EDA 专业版 CLI")
    if action=="export":
        record={}
        for key,ext in (("netlist",".net"),("bom",".csv"),("drc",None)):
            try:
                value=call(ws,config,"export_"+key)["result"]
                if ext:
                    name="generated/eda-"+key+"-"+uuid4().hex[:8]+ext
                    value=ws.edit(name,value["text"])
                record[key]=value
            except Exception as exc:
                record[key]={"error":str(exc)}
        return {"action":"export","result":record,"partial":any("error" in v for v in record.values()) or record["drc"].get("passed") is not True}
    if action=="status":
        result=run([e,"doctor"],ws.root,15)
    elif action in SCRIPTS:
        sid=config.get("eda_session","")
        if not re.fullmatch(r"[0-9a-fA-F-]{36}",sid):
            raise ValueError("请在设置中填入官方 CLI 会话 UUID")
        mark=uuid4().hex
        inp={"keyword":keyword[:100],"label":"ElectroAgent 分压 "+mark[:8],"slug":"electroagent-"+mark[:12]}
        source=ws.backup/("eda-"+mark+".js")
        # JSON data literal. Tool callers can select only an action from SCRIPTS.
        atomic(source,("const input="+json.dumps(inp,ensure_ascii=True)+";\n"+SCRIPTS[action]).encode())
        try:
            budget="12000" if action.startswith("export_") else "45000"
            result=run([e,"invoke","--session",sid,"--timeout",budget,"--code-file",source],ws.root,55)
        finally:
            source.unlink(missing_ok=True)
    else:
        raise ValueError("未知 EDA 操作")
    try:
        payload=json.loads(result["stdout"])
    except (ValueError,KeyError) as exc:
        raise ValueError("CLI 未返回可读取的 JSON，请检查版本与本地连接") from exc
    if not payload.get("ok"):
        raise ValueError("EDA 官方接口执行失败："+str(payload.get("error") or payload.get("message") or payload)[:500])
    value=payload.get("value")
    return {"action":action,"result":value,"cli_duration_ms":payload.get("durationMs")}
