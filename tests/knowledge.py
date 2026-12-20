"""Knowledge retrieval and local document regression. Run with python -m tests.knowledge."""
import argparse
import io
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from electroagent.knowledge import legacy_key
from electroagent.server import App

CASES = {
"F103":[
("STM32F103C8T6 Flash SRAM 主频是多少？","F1-01"),
("STM32F103CBT6 多少 Flash？","F1-01"),
("STM32F103RCT6 和 STM32F103VET6 封装 SRAM 有何差异？","F1-02"),
("STM32F103C8 PA9 PA10 默认 USART1 复用？","F1-03"),
("STM32F103 GPIO 重映射 AFIO、CRL 和 CRH","F1-04"),
("STM32F103 PLL APB1 时钟树","F1-05"),
("STM32F103 DMA 通道映射与循环模式","F1-06"),
("STM32F103 ADC 校准和采样","F1-07"),
("STM32F103 TIM PWM PSC ARR 计算","F1-08"),
("STM32F103VET6 DAC 输出 PA4 PA5","F1-11")],
"F4":[
("STM32F407VG MCU 容量 168MHz CCM SRAM","F4-01"),
("STM32F429ZI LTDC DMA2D LCD","F4-02"),
("STM32F407 GPIO MODER AFR AF 复用","F4-03"),
("STM32F429 PLLM PLLN PLLP","F4-04"),
("STM32F407 DMA Stream Channel FIFO 缓冲","F4-05"),
("STM32F429 ADC 公共配置 DAC 触发","F4-06"),
("STM32F4 TIMPRE 定时器 APB","F4-07"),
("STM32F407 UART 波特率 SPI CPOL","F4-08"),
("STM32F407 USB HS ULPI Ethernet MAC PHY","F4-09"),
("STM32F429 RTC LSE 备份域低功耗","F4-10")],
"H7":[
("STM32H743ZI 480MHz 主频 Flash 容量","H7-01"),
("STM32H723ZG 550MHz Flash 封装","H7-02"),
("STM32H743 D1 D2 D3 时钟域 PLL2","H7-03"),
("STM32H723 GPIO EXTI NVIC PWM 时钟","H7-04"),
("STM32H7 D-Cache DMA 缓存怎么保证一致？","H7-05"),
("STM32H743 DMAMUX BDMA MDMA DTCM","H7-06"),
("STM32H723 ADC3 ADC12 校准","H7-07"),
("STM32H743 ADC DAC 触发 DMA 对齐","H7-08"),
("STM32H743 FDCAN 消息RAM 位时序","H7-09"),
("STM32H7 FreeRTOS 栈溢出与中断优先级","H7-11")],
"analog":[
("半导体掺杂的漂移和扩散","A-01"),
("PN 结势垒和肖克利二极管方程","A-02"),
("BJT 三极管共射静态工作点 gm 小信号","A-04"),
("MOSFET 共源阈值和跨导","A-05"),
("多级放大级联和级间负载","A-06"),
("差分放大器如何算共模抑制比 CMRR","A-07"),
("反相同相运放增益与虚短条件","A-08"),
("负反馈环路增益和相位裕度","A-09"),
("文氏桥正弦振荡起振和稳幅","A-11"),
("如何计算一阶 RC 低通高通截止频率？","A-13")],
"digital":[
("二进制补码 BCD 格雷码","D-01"),
("德摩根定律与卡诺图如何化简逻辑","D-02"),
("优先编码器和低有效译码器","D-05"),
("2选1 多路数据选择器真值表","D-06"),
("一位全加器进位与异或","D-07"),
("D触发器、透明锁存器与建立保持时间","D-08"),
("Moore Mealy 有限状态机","D-09"),
("计数器同步异步模10","D-10"),
("施密特脉冲整形迟滞和去抖","D-13"),
("R-2R DAC 梯形 D/A 转换","D-15")]
}


def test_pdf(path, text):
    pdf = PdfWriter()
    page = pdf.add_blank_page(width=450,height=360)
    stream = DecodedStreamObject()
    stream.set_data(("BT /F1 12 Tf 30 300 Td ("+text+") Tj ET").encode())
    page[NameObject("/Contents")] = pdf._add_object(stream)
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"):DictionaryObject({NameObject("/F1"):DictionaryObject({
            NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),
            NameObject("/BaseFont"):NameObject("/Helvetica")})})})
    pdf.add_blank_page(width=450,height=360)
    pdf.write(path)


def verify(folder):
    lab = folder/"workspace"
    lab.mkdir()
    app = App(lab,folder/"state")
    kb,ws=app.knowledge,app.ws
    catalog=kb.catalog(ws)
    groups=[]
    for group,cases in CASES.items():
        for number,(query,expected) in enumerate(cases,1):
            result=kb.search(query,ws)
            ids=[c["id"] for c in result]
            card=next((c for c in result if c["id"]==expected),{})
            groups.append({"group":group,"id":f"{group}-{number:02d}","query":query,"expected":expected,
                "top5":ids,"rank":ids.index(expected)+1 if expected in ids else None,
                "source":{k:card[k] for k in ("title","source_title","url","locator","version","formula") if k in card},
                "pass":expected in ids and card.get("url","").startswith("https://") and bool(card["locator"])})
    checks={}
    checks["series_f4_only"]=all(r["series"]==["F4"] for r in kb.search("GPIO",ws,series="F4"))
    checks["compare_f1_f4"]={"F1-04","F4-03"} <= {r["id"] for r in kb.search("STM32F103C8T6 与 STM32F429 的 GPIO 寄存器区别",ws)}
    checks["unknown_mcu"]=kb.search("STM32F401 GPIO",ws)==[]
    checks["unknown_query"]=kb.search("查询资料 XYZQ9981",ws)==[]
    checks["formula_and_source"]=all(r["formula"] and r["source_id"]=="MIT-A" for r in kb.search("截止频率",ws,source="MIT-A",topic="滤波"))
    checks["catalog_bibliographic"]=sum(s["status"]=="bibliographic" for s in catalog["sources"])==4
    (lab/"notes.txt").write_text("ElectroToken552 原始记录 VOUT=VIN*2/3\n","utf8")
    imported=kb.import_file(ws,"notes.txt",{"title":"编译实验","version":"2026-12","category":"general"})
    checks["txt_index"]=imported["chunks"]==1 and kb.search("ElectroToken552",ws)[0]["version"]=="2026-12"
    (lab/"notes.txt").write_text("ElectroToken552 更新记录 VOUT=VIN/2\n","utf8")
    kb.rebuild(ws,imported["id"])
    checks["rebuild"]=any("更新" in r["snippet"] for r in kb.search("ElectroToken552",ws))
    other=folder/"other"
    other.mkdir()
    app.set_workspace(other)
    checks["workspace_scope"]=not any(r["id"].startswith("DOC-") for r in kb.search("ElectroToken552",app.ws))
    app.set_workspace(lab)
    kb.remove(ws,imported["id"])
    checks["index_only_delete"]=(lab/"notes.txt").is_file() and not any(r["id"].startswith("DOC-") for r in kb.search("ElectroToken552",ws))
    legacy=legacy_key(ws,"old.txt")
    with app.state.connect() as con:
        con.execute("INSERT INTO cards VALUES(?,?,?,?,?,?)",(legacy+"-0","old","legacy","ArchiveToken947",
                                                           "本地工作区/old.txt","文本字符 1–15"))
    app.knowledge.cached=None
    checks["legacy_index"]=any(r["id"].startswith(legacy) for r in kb.search("ArchiveToken947",ws))
    test_pdf(lab/"sample.pdf","ReferenceVoltage783: VOUT = VIN / 2")
    pdf=kb.import_file(ws,"sample.pdf")
    found=next(r for r in kb.search("ReferenceVoltage783",ws) if r["source_id"]==pdf["id"])
    checks["pdf_locator"]=pdf["status"]=="partial" and found["page"]==1 and found["preview"].endswith("#page=1")
    checks["pdf_formula"]="=" in found["formula"]
    checks["pdf_original_hash"]=kb.original(ws,pdf["id"]).read_bytes()==(lab/"sample.pdf").read_bytes()
    (lab/"bad.pdf").write_bytes(b"not a pdf")
    failed=kb.import_file(ws,"bad.pdf")
    checks["failure_status"]=failed["status"]=="failed" and any(s["id"]==failed["id"] and s["warnings"] for s in kb.catalog(ws)["sources"])
    try:
        kb.import_file(ws,"../outside.pdf")
    except ValueError:
        checks["workspace_boundary"]=True
    else:
        checks["workspace_boundary"]=False
    app.agent.pool.shutdown()
    return {"cases":groups,"checks":checks,"catalog":catalog}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    with TemporaryDirectory(prefix="electroagent-kb-") as path:
        report=verify(Path(path))
    if args.output:
        args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("Topic retrieval",sum(case["pass"] for case in report["cases"]),"/",len(report["cases"]))
    print("Index behaviour",sum(report["checks"].values()),"/",len(report["checks"]))
    for case in report["cases"]:
        if not case["pass"]:
            print(case["id"],case["expected"],case["top5"])
    for name,passed in report["checks"].items():
        if not passed:
            print(name,"FAIL")
    return int(not (all(case["pass"] for case in report["cases"]) and all(report["checks"].values())))


if __name__=="__main__":
    raise SystemExit(main())
