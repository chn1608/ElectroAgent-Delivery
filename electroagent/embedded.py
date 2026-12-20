import os
from pathlib import Path
import shutil
import re
import subprocess
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

def run(command,cwd,timeout=30):
    options={"creationflags":getattr(subprocess,"CREATE_NO_WINDOW",0)}
    r=subprocess.run([str(x) for x in command],cwd=cwd,capture_output=True,timeout=timeout,**options)
    def decode(data):
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:
            return data.decode("gb18030",errors="replace")
    return {"exit_code":r.returncode,"stdout":decode(r.stdout)[:24000],"stderr":decode(r.stderr)[:5000]}

def tool_path(config, key, default, binary):
    name=config.get(key) or os.environ.get("ELECTROAGENT_"+key.upper()) or shutil.which(binary)
    if not name and Path(default).is_file():
        name=default
    path=Path(name).resolve() if name else None
    return path if path and path.is_file() and path.name.lower()==binary.lower() else None

def detect(config):
    out={}
    for key,binary,default in (
        ("keil","UV4.exe","D:/keil5/UV4/UV4.exe"),
        ("armclang","armclang.exe","D:/keil5/ARM/ARMCLANG/bin/armclang.exe"),
        ("eda","lceda-pro.exe","D:/eda/lceda-pro/lceda-pro.exe")
    ):
        path=tool_path(config,key,default,binary)
        out[key]=str(path) if path else None
    return out

def analyze(ws,path=None):
    candidates=ws.files(".uvprojx")
    if not path:
        if len(candidates)!=1:
            raise ValueError(f"请指定 .uvprojx，发现 {len(candidates)} 个候选")
        path=candidates[0]
    f=ws.path(path)
    if f.suffix.lower()!=".uvprojx" or not f.is_file() or f.stat().st_size>500000:
        raise ValueError("需要可读取的 Keil .uvprojx 文件")
    text=f.read_text(encoding="utf-8-sig")
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise ValueError("不接受带 DTD 或实体声明的工程文件")
    root=ET.fromstring(text)
    result={"project":path,"targets":[],"pins":[],"peripherals":[],"init_calls":[],
            "configuration_files":[],"middleware":[],"warnings":[]}
    seen=set()
    for t in root.findall(".//Targets/Target"):
        opt=t.find("./TargetOption/TargetCommonOption")
        if opt is None:
            opt=ET.Element("TargetCommonOption")
        item={"name":t.findtext("TargetName",""),"mcu":opt.findtext("Device",""),
              "pack":opt.findtext("PackID",""),"memory":opt.findtext("Cpu",""),
              "output":opt.findtext("OutputName",""),"toolset":t.findtext("ToolsetName",""),
              "arm_compiler_6":t.findtext("uAC6","")=="1","defines":[s for s in t.findall(".//Cads//Define") if s.text],
              "include_paths":[s.text for s in t.findall(".//Cads//IncludePath") if s.text],
              "linker":t.findtext(".//ScatterFile",""),"groups":[]}
        item["defines"]=[x.text for x in item["defines"]]
        for g in t.findall("./Groups/Group"):
            files=[]
            for ff in g.findall("./Files/File"):
                name=ff.findtext("FilePath","").replace("\\","/")
                files.append(name)
                rel=(Path(path).parent/name).as_posix()
                try:
                    source=ws.path(rel)
                    if source.is_file() and source.suffix.lower() in {".h",".c",".cpp"}:
                        seen.add(rel)
                except ValueError:
                    result["warnings"].append("工作区外引用："+name)
            item["groups"].append({"name":g.findtext("GroupName",""),"files":files})
        result["targets"].append(item)
    if not result["targets"]:
        raise ValueError("Keil XML 未发现 Target")
    families=" ".join(t["pack"]+" "+str(t["groups"]) for t in result["targets"])
    result["middleware"]=[m for m in ("CMSIS","HAL","FreeRTOS","LL","StdPeriph") if re.search(r"(?i)\b"+m+r"\b|_"+m+"_",families)]
    for name in ws.files(".ioc"):
        if not ws.path(name).is_relative_to(f.parent):
            continue
        result["configuration_files"].append(name)
        for index,line in enumerate(ws.read(name)["content"].splitlines(),1):
            pin=re.match(r"^(P[A-K]\d{1,2})(?:-[^.]+)?\.Signal=(.+)$",line)
            if pin:
                result["pins"].append({"pin":pin[1],"signal":pin[2],"source":name,"line":index,"evidence":"CubeMX 配置"})
    uvopt=f.with_suffix(".uvoptx")
    if uvopt.exists():
        name=uvopt.relative_to(ws.root).as_posix()
        data=ws.read(name)["content"]
        result["configuration_files"].append(name)
        result["debug_config"]={"target_names":re.findall(r"<TargetName>([^<]+)</TargetName>",data)[:15],
                                "has_debug_configuration":"<DebugOpt" in data}
    for name in sorted(seen):
        lines=ws.read(name)["content"].splitlines()
        for index,line in enumerate(lines,1):
            clean=line.split("//")[0]
            for call in re.findall(r"\b((?:MX_\w+|SystemClock_Config|HAL_Init)\s*)\(",clean):
                if clean.rstrip().endswith(";") and not re.match(r"\s*(void|int|static|extern)\b",clean):
                    result["init_calls"].append({"call":call.strip(),"source":name,"line":index})
            for per in re.findall(r"\b((?:USART|UART|SPI|I2C|ADC|CAN|DMA|TIM|GPIO)[A-Z0-9_]+|HAL_TIM_PWM\w*|\w+_IRQHandler|xTaskCreate\w*)\b",clean):
                if per not in {x["name"] for x in result["peripherals"]}:
                    result["peripherals"].append({"name":per,"source":name,"line":index,"evidence":"源码标识符"})
    unique={}
    for p in result["pins"]:
        unique.setdefault(p["pin"],set()).add(p["signal"])
    result["warnings"] += [f"{p} 的配置存在 {len(s)} 个信号，需检查复用" for p,s in unique.items() if len(s)>1]
    return result

def build(ws,config,path,target,rebuild=False):
    tools=detect(config)
    if not tools["keil"]:
        raise ValueError("请在设置中指定 UV4.exe")
    project=analyze(ws,path)
    path=ws.path(project["project"])
    if target not in {t["name"] for t in project["targets"]}:
        raise ValueError("Target 不存在")
    with TemporaryDirectory(prefix="keil-",dir=ws.backup) as temp:
        log=Path(temp)/"build.log"
        out=run([tools["keil"],"-r" if rebuild else "-b",path,"-t",target,"-o",log],path.parent,70)
        if log.exists():
            data=log.read_bytes()
            for enc in ("utf-8-sig","gb18030","latin1"):
                try:
                    out["log"]=data.decode(enc)[:40000]
                    break
                except UnicodeDecodeError:
                    continue
        else:
            out["log"]=""
        out.update({"target":target,"verified":out["exit_code"] in {0,1} and
                    re.search(r"\b0 Error\(s\)",out["log"],re.I) is not None})
        return out

def consistency(ws,project,hardware):
    import json
    sw=analyze(ws,project)
    hw=json.loads(ws.read(hardware)["content"])
    pins={p["pin"]:p for p in sw["pins"]}
    hardware_pins=hw.get("pins",{})
    rows=[]
    for pin in sorted(pins.keys()|hardware_pins.keys()):
        s=pins.get(pin)
        h=hardware_pins.get(pin)
        known=bool(s and h and h.get("signal"))
        verdict="待确认"
        if known:
            verdict="一致" if s["signal"].upper()==h["signal"].upper() else "冲突"
            if verdict=="一致" and s["signal"].upper().startswith(("USART","UART")):
                direction="RX" if s["signal"].upper().endswith("_TX") else ("TX" if s["signal"].upper().endswith("_RX") else "")
                peer=str(h.get("peer","")).upper()
                verdict=("一致" if peer.endswith(direction) else "冲突") if peer and direction else "待确认"
            if verdict=="一致" and s["signal"].upper().startswith("I2C"):
                verdict="一致" if h.get("pullup_ohm",0)>0 else "待确认"
            if verdict=="一致" and s["signal"].upper().startswith("ADC"):
                vin=h.get("max_v")
                vref=hw.get("adc_vref_v")
                verdict=("一致" if 0<=vin<=vref else "冲突") if isinstance(vin,(int,float)) and isinstance(vref,(int,float)) else "待确认"
            if verdict=="一致" and "logic_v" in h and "mcu_logic_v" in hw:
                verdict="一致" if abs(h["logic_v"]-hw["mcu_logic_v"])<0.3 else ("一致" if h.get("level_shift") is True else "冲突")
        rows.append({"pin":pin,"software":s,"hardware":h,"hardware_source":hardware,"verdict":verdict})
    return {"rows":rows,"scope":"基于 IOC 与用户确认硬件映射，电气连接和实物状态需现场验证"}

def project_report(ws,project,output):
    result=analyze(ws,project)
    lines=["# Keil 工程审查","",f'工程文件 `{result["project"]}`',"","## Target"]
    for t in result["targets"]:
        lines.extend(["",f'- {t["name"]}，MCU {t["mcu"]}，工具集 {t["toolset"]}'])
        lines.extend(f'  - {g["name"]}，'+", ".join(g["files"]) for g in t["groups"])
    lines.extend(["","## 引脚证据","","|GPIO|信号|来源|","|---|---|---|"])
    lines.extend(f'|{p["pin"]}|{p["signal"]}|{p["source"]}:{p["line"]}|' for p in result["pins"])
    lines.extend(["","## 初始化调用","","```mermaid","flowchart LR"])
    calls=result["init_calls"]
    for i,c in enumerate(calls):
        lines.append(f'  S{i}["{c["call"]}"]')
        if i:
            lines.append(f"  S{i-1} --> S{i}")
    lines.extend(["```","","## 审查边界","源码标识符与 CubeMX 配置提供静态证据。实物接线需核验。"])
    return ws.edit(output,"\n".join(lines))
