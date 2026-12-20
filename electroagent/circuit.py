import math
import re
import xml.etree.ElementTree as ET
from collections import Counter
from threading import RLock

HEADER = "$ 1 0.000005 10.2 50 5 43 5e-11"
DEFAULTS = dict(r=10000.0,c=1e-7,f=1000.0,v=1.0,r2=10000.0)
LABELS = {"lowpass":"RC 低通","highpass":"RC 高通","step":"RC 充电","divider":"电阻分压",
          "series":"串联电阻","parallel":"并联电阻","rectifier":"半波整流","opamp":"反相运算放大"}
ENG = re.compile(r"(?<![-a-zA-Z0-9.])([+\-]?(?:\d+(?:\.\d+)?|\.\d+))\s*([pnumkKMµμ兆毫微纳皮]?)\s*(Ω|欧姆|欧|ohms?|Hz|赫兹|F|法拉|V|伏特|伏|A|安培|安)(?![a-zA-Z])",re.I)
FACTOR = {"":1,"p":1e-12,"n":1e-9,"u":1e-6,"µ":1e-6,"μ":1e-6,"m":1e-3,"k":1e3,"K":1e3,"M":1e6,
          "兆":1e6,"毫":1e-3,"微":1e-6,"纳":1e-9,"皮":1e-12}
UNIT = {"ω":"r","欧姆":"r","欧":"r","ohm":"r","ohms":"r","hz":"f","赫兹":"f",
        "f":"c","法拉":"c","v":"v","伏特":"v","伏":"v","a":"i","安培":"i","安":"i"}

def quantities(text):
    result={}
    for n,s,u in ENG.findall(text):
        try:
            key=UNIT[u.lower()]
            scale=FACTOR.get(s,FACTOR.get(s.lower(),1))
            result.setdefault(key,[]).append(float(n)*scale)
        except KeyError:
            continue
    return result

def numeric(value, positive=False):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):
        raise ValueError("参数须为有限实数")
    if positive and not 0 < value <= 1e12:
        raise ValueError("电阻、电容及频率须大于零并处于数值范围内")
    return value

def is_match_question(text):
    return ("上臂" in text and "下臂" in text and
            any(word in text for word in ("功率","戴维南","负载匹配")))

def load_match(source_v, upper_ohm, lower_ohm, loads_ohm=None):
    """Ideal DC divider with an external resistive load across the lower arm."""
    v=numeric(source_v)
    a,b=numeric(upper_ohm,True),numeric(lower_ohm,True)
    u=v*(b/(a+b))
    r=a*(b/(a+b))
    numeric(r,True)
    peak=numeric(u*u/(4*r))
    if loads_ohm is None:
        loads_ohm=[r/2,r,2*r]
    if not isinstance(loads_ohm,list) or not 1<=len(loads_ohm)<=20:
        raise ValueError("需提供 1 至 20 个负载阻值（Ω）")
    rows=[]
    for x in loads_ohm:
        load=numeric(x,True)
        voltage=u*(load/(r+load))
        power=numeric(voltage*voltage/load)
        if power>peak and not math.isclose(power,peak,rel_tol=1e-12):
            raise ValueError("负载功率超过理论上限，请检查参数")
        rows.append(dict(ohm=load,volts=voltage,watts=power))
    return dict(source_v=v,upper_ohm=a,lower_ohm=b,open_v=u,thevenin_ohm=r,
                optimum_ohm=r if v else None,max_w=peak,rows=rows)

def calculate(operation, values):
    v=[numeric(x) for x in values]
    units = ""
    if operation in {"series","parallel"} and 1 <= len(v) <= 20:
        rs=[numeric(x,True) for x in v]
        number=sum(rs) if operation=="series" else 1/sum(1/x for x in rs)
        units="Ω"
    elif operation=="ohm" and len(v)==2:
        number=v[0]/numeric(v[1],True)
        units="A"
    elif operation=="voltage" and len(v)==2:
        number=v[0]*numeric(v[1],True)
        units="V"
    elif operation=="power" and len(v)==2:
        number=v[0]*v[1]
        units="W"
    elif operation=="divider" and len(v)==3:
        r1,r2=[numeric(x,True) for x in v[1:]]
        number=v[0]*r2/(r1+r2)
        units="V"
    elif operation=="current_split" and len(v)==3:
        r1,r2=[numeric(x,True) for x in v[1:]]
        number=v[0]*r2/(r1+r2)
        units="A"
    elif operation in {"cutoff","tau"} and len(v)==2:
        tau=numeric(v[0],True)*numeric(v[1],True)
        number=1/(2*math.pi*tau) if operation=="cutoff" else tau
        units="Hz" if operation=="cutoff" else "s"
    elif operation in {"inverting","noninverting"} and len(v)==2:
        ratio=numeric(v[1],True)/numeric(v[0],True)
        number=-ratio if operation=="inverting" else 1+ratio
        units="V/V"
    else:
        raise ValueError("计算类别或参数个数不匹配")
    return {"operation":operation,"inputs":v,"value":numeric(number),"unit":units}

def make(kind, parameters):
    if kind not in LABELS:
        raise ValueError("不支持的典型拓扑")
    if set(parameters)-set(DEFAULTS):
        raise ValueError("存在未知参数")
    p=DEFAULTS | parameters
    r,c,f,v,r2=(numeric(p[k],k!="v") for k in DEFAULTS)
    if abs(v)>1000 or f>1e6 or c<1e-13:
        raise ValueError("超出示例电源、频率或电容范围")
    x,y,a,b=96,80,288,208
    ac=kind in {"lowpass","highpass","opamp","rectifier"}
    source=f"v {x} {b} {x} {y} 0 {1 if ac else 0} {f} {v} 0 0 0.5"
    ground=f"g {x} {b} {x} {b+32} 0"
    bottom=f"w {a} {b} {x} {b} 0"
    top=f"r {x} {y} {a} {y} 0 {r}"
    branch=f"r {a} {y} {a} {b} 0 {r2}"
    if kind in {"lowpass","step"}:
        branch=f"c {a} {y} {a} {b} 0 {c} 0 0"
    if kind == "highpass":
        top=f"c {x} {y} {a} {y} 0 {c} 0 0"
        branch=f"r {a} {y} {a} {b} 0 {r}"
    if kind == "rectifier":
        top=f"d {x} {y} {a} {y} 2 default"
        branch=f"r {a} {y} {a} {b} 0 {r}"
    parts=[source,top,branch,bottom,ground]
    if kind=="parallel":
        parts=[source, f"w {x} {y} 192 {y} 0",f"w 192 {y} {a} {y} 0",
               f"r 192 {y} 192 {b} 0 {r}",branch,f"w {a} {b} 192 {b} 0",
               f"w 192 {b} {x} {b} 0",ground]
    if kind=="opamp":
        # CircuitJS OpAmpElm has input posts at start x and y±16, output at end.
        parts=[f"v 96 224 96 96 0 1 {f} {v} 0 0 0.5",f"r 96 96 224 96 0 {r}",
               "w 224 96 288 96 0","a 288 112 384 112 0 12 -12 1000000",
               "w 288 128 288 224 0","w 288 224 96 224 0","g 96 224 96 256 0",
               "w 224 96 224 48 0",f"r 224 48 416 48 0 {r2}",
               "w 416 48 416 112 0","w 384 112 416 112 0"]
    return "\n".join([HEADER,*parts])+"\n"

def circuit_records(dump):
    value=dump.lstrip()
    if value.startswith("$ "):
        return value.splitlines()[1:]
    if not value.startswith("<cir ") or "<!" in value:
        raise ValueError("需要 CircuitJS 旧版文本或 cir XML 格式")
    doc=ET.fromstring(value)
    if doc.tag!="cir":
        raise ValueError("CircuitJS 的根节点必须是 cir")
    rows=[]
    for el in doc:
        if "x" not in el.attrib:
            continue
        parameters={
            "r":[el.get("r","")],
            "c":[el.get("c","")],
            "l":[el.get("l","")],
            "v":[el.get("wf","0"),el.get("fr","40"),el.get("maxv","5"),el.get("bias","0")]
        }.get(el.tag,[])
        rows.append(" ".join([el.tag,el.get("x"),el.get("f","0"),*parameters]))
    return rows

def inspect(dump):
    if not isinstance(dump,str) or len(dump)>100_000:
        raise ValueError("需要有效的 CircuitJS 文本格式")
    parent={}
    rows=[]
    def find(p):
        parent.setdefault(p,p)
        while parent[p]!=p:
            p=parent[p]
        return p
    def union(a,b):
        parent[find(b)]=find(a)
    ground=(-100000,-100000)
    flags=[]
    for line in circuit_records(dump):
        t=line.split()
        if not t or t[0] in {"o","38","h","%","?","B",".","!"}:
            continue
        if len(t)<6:
            flags.append("存在非元件记录，需用 CircuitJS 检查")
            continue
        try:
            x,y,x2,y2=map(int,t[1:5])
        except ValueError:
            flags.append("存在未解析坐标")
            continue
        code=t[0]
        a,b=(x,y),(x2,y2)
        if any(abs(n)>20000 for n in (x,y,x2,y2)):
            raise ValueError("坐标超出工作区")
        ports=[a] if code in {"g","R","O"} else [a,b]
        if code=="a" and y==y2 and x<x2:
            ports=[(x,y-16),(x,y+16),b]
        for point in ports:
            find(point)
        if code=="w":
            union(a,b)
        elif code=="g":
            union(a,ground)
        item={"id":f"E{len(rows)+1}","code":code,"ports":ports,"raw":" ".join(t[6:])}
        if code in {"r","c","l"}:
            if len(t)<7:
                raise ValueError("元件缺少参数")
            item["value"]=numeric(float(t[6]),True)
        if code=="v" and len(t)>=10:
            item["frequency_hz"]=numeric(float(t[7]),False) if t[6]=="0" else numeric(float(t[7]),True)
            item["waveform"]=t[6]
            item["amplitude_v"]=numeric(float(t[8]))
        rows.append(item)
    if not rows or len(rows)>500:
        raise ValueError("画布须包含 1–500 个元件")
    names={find(ground):"0"} if ground in parent else {}
    counts=Counter()
    for row in rows:
        nodes=[]
        for p in row["ports"]:
            rep=find(p)
            if rep not in names:
                names[rep]=f"N{len(names)+1}"
            nodes.append(names[rep])
        row["nodes"]=nodes
        if row["code"] not in {"w","g","p"}:
            counts.update(nodes)
        if row["code"] in {"r","c","l","v","d"} and len(set(nodes))<2:
            flags.append(f'{row["id"]} 两端短接')
    if "0" not in names.values():
        flags.append("未发现显式接地")
    flags.extend(f"{n} 只连接一个图元端口" for n,v in counts.items() if n!="0" and v==1)
    if any(e["code"] not in {"w","g","p","r","c","l","v","d","a","s","R","O"} for e in rows):
        flags.append("存在扩展图元，节点摘要仅用于辅助，数值以引擎为准")
    return {"elements":rows,"warnings":list(dict.fromkeys(flags)),"node_count":len(names),
            "source":"CircuitJS 文本端点与显式导线；布局按导出原样保存"}

def theory(kind, parameters):
    p=DEFAULTS|parameters
    r,c,f,v,r2=(p[k] for k in DEFAULTS)
    if kind in {"lowpass","highpass","step"}:
        tau=r*c
        fc=calculate("cutoff",[r,c])["value"]
        omega_tau=f/fc
        g=1/math.sqrt(1+omega_tau**2)
        if kind=="highpass":
            g*=omega_tau
        return {"tau_s":tau,"cutoff_hz":fc,"frequency_hz":f,
                "gain":g if kind!="step" else None,
                "phase_deg":(-math.degrees(math.atan(omega_tau)) if kind=="lowpass" else
                             90-math.degrees(math.atan(omega_tau))) if kind!="step" else None,
                "at_tau_v":v*(1-math.exp(-1)) if kind=="step" else None}
    if kind in {"divider","series","parallel"}:
        eq=calculate("parallel" if kind=="parallel" else "series",[r,r2])["value"]
        return {"eq_ohm":eq,"current_a":v/eq,"output_v":v if kind=="parallel" else v*r2/eq}
    if kind=="opamp":
        return {"gain":-r2/r,"ideal_output_peak_v":abs(v)*r2/r,"rails_v":[-12,12]}
    return {"model":"半波整流，导通压降依赖电流及引擎二极管模型","input_peak_v":abs(v)}

class Circuits:
    def __init__(self,state):
        self.state=state
        self.lock=RLock()

    def get(self,session):
        return self.state.get("circuit:"+session) or self.build(session,"lowpass",{})

    def build(self,session,kind,parameters):
        dump=make(kind,parameters)
        return self.save(session,dump,kind,DEFAULTS|parameters)

    def save(self,session,dump,kind=None,parameters=None,expected=None):
        with self.lock:
            old=self.state.get("circuit:"+session,{})
            if expected is not None and expected!=old.get("revision"):
                raise ValueError("画布版本已经更新，请读取后重试")
            details=inspect(dump)
            if kind is None and old.get("kind"):
                cand=self.recover_parameters(old,dump,details)
                if cand:
                    kind=old["kind"]
                    parameters=cand
            value={"dump":dump,"kind":kind,"parameters":parameters,
                   "summary":details,"theory":theory(kind,parameters or {}) if kind else None,
                   "revision":old.get("revision",0)+1}
            self.state.put("circuit:"+session,value)
            return value

    @staticmethod
    def recover_parameters(old,dump,details):
        old_els=old["summary"]["elements"]
        new_els=details["elements"]
        def shape(rows):
            return [(e["code"],tuple(map(tuple,e["ports"])),tuple(e["nodes"])) for e in rows if e["code"]!="p"]
        if shape(old_els)!=shape(new_els):
            return None
        p=dict(old["parameters"])
        rs=[e["value"] for e in new_els if e["code"]=="r"]
        cs=[e["value"] for e in new_els if e["code"]=="c"]
        vs=[e for e in new_els if e["code"]=="v"]
        if len(vs)!=1 or any("amplitude_v" not in e for e in vs) or not rs:
            return None
        old_source=next((e for e in old_els if e["code"]=="v"),{})
        if old_source.get("waveform")!=vs[0].get("waveform"):
            return None
            return None
        p.update(r=rs[0],v=vs[0]["amplitude_v"],f=vs[0]["frequency_hz"] or p["f"])
        if cs:
            p["c"]=cs[0]
        if len(rs)>1:
            p["r2"]=rs[1]
        return p
