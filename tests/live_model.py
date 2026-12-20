"""Live API smoke test using the user's DPAPI credential in place; never prints it."""
import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from electroagent.server import App,ROOT
from electroagent.state import State
from electroagent.provider import Provider

def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--credential-state",type=Path,required=True)
    args=parser.parse_args()
    live=State(args.credential_state)
    with TemporaryDirectory(prefix="electroagent-live-test-") as temp:
        app=App(ROOT/"examples",temp)
        app.state.put("config",live.get("config",{}))
        app.provider.store=Provider(live).store
        evidence={}
        try:
            evidence["connection"]=app.provider.test()
        except Exception as e:
            evidence["connection"]={"error":str(e)}
        prompts=[
            "调用计算工具。输入 12 V，串联的上臂 10 kΩ，下臂 20 kΩ。求下臂对地输出，写明单位。",
            "建立 10 kΩ、100 nF、1 kHz、1 V 幅值的 RC 低通画布。调用工具后读回实际画布并说明截止频率。",
            "把当前电路电阻改成 20 kΩ。保留电容与信号源参数，用工具读回画布并说明截止频率变化。"
        ]
        if evidence["connection"].get("reachable"):
            results=[]
            for p in prompts:
                tid=app.agent.start("live-evidence",p,"model")
                for _ in range(600):
                    row=app.state.task(tid)
                    if row["status"] not in {"queued","running","approval"}:
                        break
                    sleep(.2)
                results.append(row)
                (ROOT/"reports/deepseek-live.json").write_text(json.dumps(evidence|{"tasks":results},ensure_ascii=False,indent=2),encoding="utf8")
                print(row["status"],row["answer"][:500],flush=True)
            evidence["tasks"]=results
            img=ROOT/"reports/figures/rc-topology.png"
            try:
                evidence["vision"]=app.api("POST","/api/image",{},{"mime":"image/png",
                                    "data":base64.b64encode(img.read_bytes()).decode()})
            except Exception as e:
                evidence["vision"]={"error":str(e)}
        app.agent.pool.shutdown()
    (ROOT/"reports/deepseek-live.json").write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding="utf8")
    print(json.dumps({k:v for k,v in evidence.items() if k!="tasks"},ensure_ascii=False)[:1800],flush=True)
if __name__=="__main__":
    main()
