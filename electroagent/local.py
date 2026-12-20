import re
from . import circuit
CALCULATIONS={
    "series":("串联等效电阻","各电阻直接相加"),
    "parallel":("并联等效电阻","各支路电导相加，再取倒数"),
    "ohm":("电流","I = V / R"),
    "voltage":("电压","V = I × R"),
    "power":("直流功率","P = V × I"),
    "divider":("空载分压","Vout = Vin × R2 / (R1 + R2)，R2 是下臂"),
    "current_split":("第一支路电流","I1 = I × R2 / (R1 + R2)"),
    "cutoff":("一阶 RC 截止频率","fc = 1 / (2πRC)，R 用 Ω，C 用 F"),
    "tau":("RC 时间常数","τ = RC，经过一个时间常数时达到阶跃变化量的约 63.2%"),
    "inverting":("理想反相增益","Av = −Rf / Rin，运放位于线性负反馈区"),
    "noninverting":("理想同相增益","Av = 1 + Rf / Rg，运放位于线性负反馈区"),
}

def display(tool,data):
    if tool=="calculate":
        name,formula=CALCULATIONS[data["operation"]]
        inputs="、".join(f"{x:.8g}" for x in data["inputs"])
        return (f'{name}结果为 {data["value"]:.9g} {data["unit"]}。\n'
                f'依据 {formula}。工具输入（SI）为 {inputs}。')
    if tool=="knowledge":
        return "\n\n".join(
            f'**{x["title"]}** 〔{x["id"]}〕\n{x["snippet"]}' + (f'\n公式：{x["formula"]}' if x["formula"] else "")
            + f'\n出处 {x["source_title"]} {x["version"]} · {x["locator"]} · {x["url"]}'
            for x in data) or "知识库未检索到匹配卡片。请核对芯片型号、封装和外设名称。"
    if tool in {"circuit_build","circuit_read"}:
        kinds=circuit.LABELS
        summary=data["summary"]
        text=f'画布修订 {data["revision"]}，{kinds.get(data["kind"],"用户导入电路")}，{summary["node_count"]} 个节点。'
        explanation={"lowpass":"串联 R 限制电容充放电，横跨 C 的输出随频率升高而衰减。",
                     "highpass":"串联 C 隔离直流，R 提供通路，横跨 R 的输出保留较高频率。",
                     "step":"恒定阶跃经 R 给 C 充电，初始电压由导入状态决定。",
                     "divider":"两只串联电阻分配电源电压，默认从下臂对地取样。",
                     "opamp":"反馈电阻与输入电阻之比决定反相增益，实际输出受供电轨限制。",
                     "rectifier":"二极管正向导通、反向截止，负载电阻提供回路。"}
        text+=" "+explanation.get(data["kind"],"")
        th=data["theory"] or {}
        if "cutoff_hz" in th:
            text+=f' 理论截止频率 {th["cutoff_hz"]:.6f} Hz，时间常数 {th["tau_s"]:.6g} s。'
        elif "output_v" in th:
            text+=f' 理论输出 {th["output_v"]:.6g} V，源电流幅值 {abs(th["current_a"]):.6g} A。'
        elif "gain" in th:
            text+=f' 理想增益 {th["gain"]:.6g} V/V。'
        if summary["warnings"]:
            text+=" 拓扑检查："+ "；".join(summary["warnings"])
        return text
    if tool=="circuit_measurement":
        return f'仿真采样来自 CircuitJS 修订 {data["revision"]}，{data["count"]} 个时域采样点。'+str(data["metrics"])
    if tool=="keil_analyze":
        return "工程 "+data["project"]+"，"+ "、".join(f'{t["name"]} / {t["mcu"]}' for t in data["targets"])+ "。\n"+ "\n".join(
            f'{p["pin"]} → {p["signal"]}（{p["source"]}:{p["line"]}）' for p in data["pins"])
    if tool=="interface_check":
        return "\n".join(f'{r["pin"]} {r["verdict"]}，硬件映射来源 {r["hardware_source"]}' for r in data["rows"])
    if tool=="keil_build":
        return data["log"]
    if tool=="read_file":
        return f'{data["path"]}\n'+data["content"][:6000]
    if tool in {"edit_file","keil_report","transfer_file"}:
        return "已保存 "+str(data.get("destination") or data["path"])+"，文件差异及证据见工具记录。"
    from .state import encode
    return encode(data)[:7000]

def read_path(path,text):
    args={"path":path}
    lines=re.search(r"第\s*(\d+)\s*[–—~至到-]\s*(\d+)\s*行",text)
    if lines:
        args.update(start=int(lines[1]),end=int(lines[2]))
    return [("read_file",args)]

def plan(text,active):
    lower=text.lower()
    q=circuit.quantities(text)
    rs,cs,fs,vs,amps=(q.get(k,[]) for k in ("r","c","f","v","i"))
    def anyof(*words):
        return any(w in lower for w in words)
    paths=re.findall(r"[`“\"]([^\s`”\"]+\.[A-Za-z0-9]+)[`”\"]|(?<![\w./-])([a-zA-Z0-9_./-]+\.(?:uvprojx|ioc|json|txt|md|c|h|pdf|csv|net))(?![a-zA-Z])",text)
    paths=[a or b for a,b in paths]
    project=next((x for x in paths if x.endswith(".uvprojx")),"stm32/ElectroLab.uvprojx")
    quoted=re.findall(r'[“"]([^”"]+)[”"]',text)
    if anyof("接口一致","软件硬件","软硬件","对接冲突"):
        json_path=next((p for p in paths if p.endswith(".json")),"stm32/hardware.json")
        return [("keil_analyze",{"path":project}),("interface_check",{"project":project,"hardware":json_path})]
    if paths and paths[0].lower().endswith((".net",".csv")) and anyof("读取","打开","显示","查看"):
        return read_path(paths[0],text)
    if "eda" in lower or "嘉立创" in lower:
        act="status"
        if anyof("连接探测","会话探测"): act="probe"
        if anyof("元件库","器件库"): return [("eda_query",{"action":"library","keyword":quoted[-1] if quoted else "0603WAF1001T5E"})]
        if anyof("创建","绘制","生成"): return [("eda_write",{"action":"generate"})]
        if anyof("导出","bom","网表"): return [("eda_write",{"action":"export"})]
        if anyof("读取","原理图"): act="read"
        return [("eda_query",{"action":act})]
    if anyof("编译","重建") and anyof("keil",".uvprojx","electrolab"):
        name=re.search(r"Target\s*[=:：]?\s*([a-zA-Z0-9_.-]+)",text,re.I)
        return [("keil_build",{"path":project,"target":name[1] if name else "ElectroLab","rebuild":anyof("重建","重新")})]
    if anyof("审查报告","工程报告") and anyof("keil","工程"):
        return [("keil_report",{"project":project,"output":next((p for p in paths if p.endswith(".md")),"generated/keil-review.md")})]
    if anyof("keil", ".uvprojx","引脚分配","mcu 型号","初始化流程") and not anyof("工具链","编译器安装"):
        return [("keil_analyze",{"path":project})]
    if anyof("工具链","工具状态","安装检测"):
        return [("tool_status",{})]
    if anyof("文件列表","文件树","列出","有哪些文件") and not anyof("知识","器件"):
        return [("list_files",{})]
    if anyof("搜索","查找") and anyof("工作区","源码","文件"):
        word=(quoted[-1] if quoted else text.split("：")[-1].strip()).rstrip("。")
        return [("search_files",{"query":word})]
    if paths and anyof("复制","重命名","移动") and len(paths)>=2:
        return [("transfer_file",{"path":paths[0],"destination":paths[1],"move":not anyof("复制")})]
    if paths and anyof("写入","新建","创建","替换","修改") and quoted:
        args={"path":paths[0],"content":quoted[-1]}
        if anyof("替换") and len(quoted)>=2:
            args["match"]=quoted[-2]
        return [("edit_file",args)]
    if paths and anyof("读取","打开","显示","查看"):
        return read_path(paths[0],text)
    if anyof("测量","测得","示波器","电压表","电流表","仿真读数") and not anyof("创建","生成","搭建","设计"):
        return [("circuit_read",{}),("circuit_measurement",{})]
    if anyof("当前","画布","刚才","改成","调整为"):
        if anyof("改成","改为","调整为","调整到","设为") and active.get("kind"):
            changes={}
            for key,seq in zip(("r","c","f","v"),(rs,cs,fs,vs)):
                if seq:
                    changes[key]=seq[-1]
            if not changes:
                raise ValueError("请输入带单位的修改值")
            if anyof("r2","下臂","反馈电阻") and "r" in changes:
                changes["r2"]=changes.pop("r")
            return [("circuit_build",{"kind":active["kind"],"parameters":active["parameters"]|changes})]
        return [("circuit_read",{})]
    if anyof("创建","生成","搭建","构建","加载","仿真") and anyof("低通","高通","充电","分压","串联","并联","整流","反相"):
        kind=next(k for terms,k in [
               (("低通",),"lowpass"),(("高通",),"highpass"),(("充电",),"step"),(("分压",),"divider"),
               (("整流",),"rectifier"),(("反相",),"opamp"),(("并联",),"parallel"),(("串联",),"series")]
               if anyof(*terms))
        pp={k:arr[0] for k,arr in [("r",rs),("c",cs),("f",fs),("v",vs)] if arr}
        if len(rs)>1:
            pp["r2"]=rs[1]
        return [("circuit_build",{"kind":kind,"parameters":pp}),("circuit_read",{})]
    operation=None
    values=[]
    if anyof("截止") and rs and cs:
        operation,values="cutoff",rs[:1]+cs[:1]
    elif anyof("时间常数","τ") and rs and cs:
        operation,values="tau",rs[:1]+cs[:1]
    elif anyof("分流") and amps and len(rs)>=2:
        operation,values="current_split",amps[:1]+rs[:2]
    elif anyof("分压") and vs and len(rs)>=2:
        operation,values="divider",vs[:1]+rs[:2]
    elif anyof("同相",'非反相') and len(rs)>=2:
        operation,values="noninverting",rs[:2]
    elif anyof("反相") and len(rs)>=2:
        operation,values="inverting",rs[:2]
    elif anyof("并联","串联") and rs:
        operation,values=("parallel" if anyof("并联") else "series"),rs
    elif anyof("功率") and vs and amps:
        operation,values="power",vs[:1]+amps[:1]
    elif anyof("电流","欧姆定律") and vs and rs:
        operation,values="ohm",vs[:1]+rs[:1]
    elif anyof("电压","欧姆定律") and amps and rs:
        operation,values="voltage",amps[:1]+rs[:1]
    if operation:
        return [("calculate",{"operation":operation,"values":values})]
    return [("knowledge",{"query":text})]

def local(agent,tid,session,text,ctl):
    actions=plan(text,agent.circuits.get(session))
    agent.state.event(tid,"plan",{"expected":[name for name,_ in actions]})
    answer=[]
    error=[]
    for name,args in actions:
        out=agent.invoke(tid,session,ctl,name,args)
        if out["ok"]:
            summary=display(name,out["result"])
            if summary not in answer:
                answer.append(summary)
        else:
            error.append(out["error"])
    if error and not answer:
        raise ValueError("\n".join(error))
    return "\n".join([*answer,*error])
