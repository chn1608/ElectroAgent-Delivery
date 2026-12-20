import json
import math
import re
import shutil
import sqlite3
import subprocess
import tempfile
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from threading import RLock
from urllib.parse import quote

from .workspace import LIMIT

CATEGORIES = {"stm32": "STM32 单片机", "analog": "模拟电子技术",
              "digital": "数字电子技术", "general": "通用与本地资料"}
DEVICE = re.compile(r"(?<![a-z0-9])(?:stm32)?(f[0147]\d{2}|h7[a-b]\d|h7\d{2})([a-z0-9]{0,4})(?![a-z0-9])", re.I)
SERIES = re.compile(r"(?<![a-z0-9])(?:stm32)?(f[14]|h7)(?![a-z0-9])(?:系列)?", re.I)
TERMS = re.compile(r"[a-z0-9]+|[\u3400-\u9fff]+")
ALIASES = (
    ("usart", "uart", "串口", "波特率"), ("i2c", "iic", "两线总线"),
    ("rcc", "时钟树", "时钟配置"), ("gpio", "通用io", "引脚复用"),
    ("exti", "外部中断"), ("pwm", "占空比"), ("adc", "模数", "a/d"),
    ("dac", "数模", "d/a"), ("运算放大器", "运放", "opamp"),
    ("三极管", "bjt", "双极型晶体管"), ("场效应管", "mosfet", "mos管"),
    ("截止频率", "转折频率", "带宽"), ("触发器", "flip flop", "flip-flop"),
    ("缓存", "cache", "高速缓存"), ("sram", "静态随机存储器"),
)
SOURCE_FIELDS = ("id", "category", "series", "models", "kind", "publisher", "version",
                 "revised", "title", "url", "scope", "license")
OCR_LIMIT = 15


def device_names(text):
    return {(group+suffix).upper() for group, suffix in DEVICE.findall(text)}


def tokens(text):
    result = []
    for term in TERMS.findall(text.casefold()):
        if term[0].isascii():
            result.append(term)
        elif len(term) == 1:
            result.append(term)
        else:
            result.extend(term[i:i+2] for i in range(len(term)-1))
    return Counter(result)


def records(path, fields):
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line or line.startswith("#"):
            continue
        values = [p.strip() for p in line.split("|")]
        if len(values) != len(fields):
            raise ValueError(f"{path.name} 第 {number} 行字段数量错误")
        yield dict(zip(fields, values))


def legacy_key(ws, path):
    return "DOC-" + sha256((str(ws.root)+"/"+path).encode()).hexdigest()[:14]


class SearchIndex:
    def __init__(self, cards):
        self.cards = cards
        self.postings = defaultdict(list)
        self.norms = []
        counts = Counter()
        vectors = []
        for row in cards:
            words = tokens(" ".join((row["title"], row["tags"], row["topic"], row["snippet"], row["formula"])))
            vectors.append(words)
            counts.update(words.keys())
        self.idf = {word: 1+math.log((len(cards)+1)/(n+1)) for word, n in counts.items()}
        for idx, words in enumerate(vectors):
            vector = {term: (1+math.log(count))*self.idf[term] for term, count in words.items()}
            self.norms.append(math.sqrt(sum(v*v for v in vector.values())) or 1)
            for term, value in vector.items():
                self.postings[term].append((idx, value))

    def similarity(self, query):
        terms = {term: (1+math.log(count))*self.idf[term]
                 for term, count in tokens(query).items() if term in self.idf}
        norm = math.sqrt(sum(v*v for v in terms.values())) or 1
        hits = Counter()
        for term, weight in terms.items():
            for idx, value in self.postings[term]:
                hits[idx] += weight*value
        return {idx: value/(norm*self.norms[idx]) for idx, value in hits.items()}


class Knowledge:
    def __init__(self, state, root):
        self.state = state
        self.lock = RLock()
        self.cached = None
        base = Path(root)/"knowledge_base"
        self.sources = {}
        for source in records(base/"sources.txt", SOURCE_FIELDS):
            source.update(series=source["series"].split(), models=source["models"].split(),
                          path="", status="bibliographic" if source["kind"] == "教材目录" else "curated")
            self.sources[source["id"]] = source
        self.builtins = []
        for category_file in ("stm32", "analog", "digital"):
            for row in records(base/(category_file+".txt"),
                               ("id", "source_id", "topic", "title", "tags", "locator", "formula", "snippet")):
                self.builtins.append(self.enrich(row, self.sources[row["source_id"]]))
        prior = {"KB-01":"F103-MD", "KB-02":"TI-LM358", "KB-03":"TI-LM358B", "KB-04":"NEX-D",
                 "KB-05":"CIRCUITJS", "KB-06":"NXP-I2C", "KB-07":"TI-LM358B", "KB-08":"CIRCUITJS"}
        for id_, title, tags, snippet, url, locator in json.loads((base/"cards.json").read_text(encoding="utf-8")):
            source = self.sources[prior[id_]]
            self.builtins.append(self.enrich(dict(id=id_, title=title, tags=tags, snippet=snippet,
                locator=locator, topic=title, formula="", url=url), source))
        with state.connect() as con:
            con.execute("CREATE TABLE IF NOT EXISTS cards(id TEXT PRIMARY KEY,title TEXT,tags TEXT,snippet TEXT,url TEXT,locator TEXT)")
            con.execute("CREATE TABLE IF NOT EXISTS kb_imports(scope TEXT, id TEXT, source TEXT NOT NULL, PRIMARY KEY(scope,id))")
            con.execute("CREATE TABLE IF NOT EXISTS kb_passages(scope TEXT, source_id TEXT, id TEXT, passage TEXT NOT NULL, PRIMARY KEY(scope,source_id,id))")

    @staticmethod
    def enrich(row, source):
        return {**row, "source_id": source.get("id", row.get("id", "")),
                "source_title": source.get("title", ""),
                "category": source.get("category", "general"), "series": source.get("series", []),
                "models": source.get("models", []), "kind": source.get("kind", "知识卡"),
                "publisher": source.get("publisher", ""), "version": source.get("version", ""),
                "status": source.get("status", "curated"), "url": row.get("url") or source.get("url", "")}

    def imported(self, ws):
        if ws is None:
            return {}, []
        scope = str(ws.root)
        with self.state.connect() as con:
            sources = {key: json.loads(source) for key, source in
                       con.execute("SELECT id,source FROM kb_imports WHERE scope=?", (scope,))}
            rows = [self.enrich(json.loads(raw), sources[source_id]) for source_id, raw in
                    con.execute("SELECT source_id,passage FROM kb_passages WHERE scope=? ORDER BY source_id,id", (scope,))]
            con.row_factory = sqlite3.Row
            for old in con.execute("SELECT * FROM cards WHERE id LIKE 'DOC-%'"):
                row = dict(old)
                path = row["url"].removeprefix("本地工作区/")
                key = legacy_key(ws, path)
                if not row["id"].startswith(key+"-"):
                    continue
                if key in sources and sources[key]["status"] != "legacy":
                    continue
                source = sources.setdefault(key, {"id":key, "title":row["title"], "url":row["url"],
                    "category":"general", "series":[], "models":[], "path":path, "kind":"本地文档",
                    "status":"legacy", "scope":"V1.0 工作区索引", "chunks":0})
                source["chunks"] += 1
                rows.append(self.enrich({**row, "topic":row["title"], "formula":""}, source))
        return sources, rows

    def catalog(self, ws):
        with self.lock:
            imported, cards = self.imported(ws)
        counts = Counter(card["source_id"] for card in [*self.builtins, *cards])
        return {"categories": CATEGORIES, "total_cards": len(self.builtins)+len(cards),
                "ocr_ready": bool(shutil.which("tesseract") and shutil.which("pdftoppm")),
                "sources": [{**source, "chunks": counts[source["id"]]}
                            for source in [*self.sources.values(), *imported.values()]]}

    def search(self, query="", ws=None, *, series="", model="", category="", source="", topic="", limit=5):
        query = query.strip()[:500].casefold()
        if not any((query, series, model, category, source, topic)):
            raise ValueError("请输入器件、主题或选择资料筛选项")
        explicit = device_names(model or query)
        if model and not explicit:
            return []
        if series and series.upper() not in {"F1","F4","H7"}:
            return []
        if series and any(device[:2] != series.upper() for device in explicit):
            return []
        wanted = {series.upper()} if series else {v.upper() for v in SERIES.findall(query)}
        if explicit:
            wanted |= {device[:2] for device in explicit}
        scope = str(ws.root) if ws else ""
        with self.lock:
            if self.cached is None or self.cached[0] != scope:
                _, imported = self.imported(ws)
                self.cached = (scope, SearchIndex([*self.builtins, *imported]))
            index = self.cached[1]
        clean = SERIES.sub("", DEVICE.sub("", query))
        clean = re.sub(r"(什么是|有什么|如何|怎么|为什么|怎样|请解释|请说明|查询|相关资料|资料|请查|请问|以及|系列|型号)", " ", clean)
        expanded = clean
        for aliases in ALIASES:
            if any(self.matches(alias, clean) for alias in aliases):
                expanded += " " + " ".join(aliases)
        similarity = index.similarity(expanded)
        ranked = []
        for idx, row in enumerate(index.cards):
            row_series = set(row["series"])
            row_models = set(row["models"])
            if category and row["category"] != category or source and row["source_id"] != source:
                continue
            if wanted and not row_series.intersection(wanted):
                continue
            if explicit and not any(self.compatible(device, ref) for device in explicit for ref in row_models):
                continue
            if topic.strip() and topic.casefold() not in (row["topic"]+" "+row["locator"]+" "+row["tags"]).casefold():
                continue
            keywords = row["tags"].casefold().split()
            lexical = sum(1+min(len(tag), 8)/8 for tag in keywords if self.matches(tag, clean))
            if not lexical and clean.strip(" :：、，。？?/-") and similarity.get(idx,0) < .115:
                continue
            exact = sum(device == ref for device in explicit for ref in row_models)
            value = lexical+3*similarity.get(idx,0)+0.12*exact
            ranked.append((value, row))
        ranked.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
        maximum = max(1, min(int(limit), 60))
        if len(explicit) > 1 or len(wanted) > 1:
            if len(explicit) > 1:
                buckets = {device: [p for p in ranked if any(self.compatible(device, ref) for ref in p[1]["models"])]
                           for device in sorted(explicit)}
            else:
                buckets = {series: [p for p in ranked if series in p[1]["series"]] for series in sorted(wanted)}
            first = [bucket[0] for bucket in buckets.values() if bucket and bucket[0][0] > 0]
            first_ids = {row["id"] for _, row in first}
            ranked = list({row["id"]:(score,row) for score,row in first}.values()) + [
                p for p in ranked if p[1]["id"] not in first_ids]
        return [dict(row, score=round(score,3)) for score,row in ranked[:maximum]]

    @staticmethod
    def matches(term, text):
        return bool(re.search(r"(?<![a-z0-9])"+re.escape(term)+r"(?![a-z0-9])", text)) if term.isascii() else term in text

    @staticmethod
    def compatible(query, ref):
        return query == ref or query.startswith(ref) or len(query) == 4 and ref.startswith(query)

    def extract(self, file, use_ocr):
        pdf = file.suffix.lower() == ".pdf"
        if not pdf and file.suffix.lower() not in {".txt", ".md", ".csv"}:
            raise ValueError("知识库接受 PDF、TXT、Markdown 或 CSV 文件")
        if not file.is_file() or file.stat().st_size > (40_000_000 if pdf else LIMIT):
            raise ValueError("文件不存在或超出导入上限（PDF 40 MB，文本 200 KB）")
        if not pdf:
            return [(None, file.read_text(encoding="utf-8-sig"))], [], "utf-8"
        with file.open("rb") as header:
            if header.read(5)!=b"%PDF-":
                raise ValueError("PDF 文件头无效")
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError
        try:
            reader = PdfReader(file)
            total = len(reader.pages)
            warnings = [f"只处理前 160 页，共 {total} 页"] if total > 160 else []
            pages, scanned = [], []
            for num, page in enumerate(reader.pages[:160], 1):
                try:
                    data = page.get_contents()
                    if data is not None and len(data.get_data()) > 4_000_000:
                        warnings.append(f"第 {num} 页内容流超过解析上限")
                        scanned.append(num)
                        continue
                    content = (page.extract_text(extraction_mode="layout") or "").strip()
                except (PyPdfError, ValueError):
                    content = ""
                if len(re.sub(r"\W", "", content)) >= 15:
                    pages.append((num, content[:24000]))
                else:
                    scanned.append(num)
        except (PyPdfError, OSError) as err:
            raise ValueError(f"PDF 无法读取，或需要解密（{type(err).__name__}）") from err
        if not scanned:
            return pages, warnings, "pypdf"
        pdftoppm, tesseract = shutil.which("pdftoppm"), shutil.which("tesseract")
        if not use_ocr or not (pdftoppm and tesseract):
            warnings.append(f"{len(scanned)} 页缺少可提取文字，等待 OCR。需启用 OCR 并安装 Poppler、Tesseract 及所需语言包。")
            return pages, warnings, "pypdf"
        failed = []
        with tempfile.TemporaryDirectory(prefix="electroagent-ocr-") as tmp:
            prefix = str(Path(tmp)/"page")
            available = subprocess.run([tesseract,"--list-langs"], capture_output=True, timeout=8,
                                       encoding="utf-8", errors="replace", check=True).stdout.splitlines()
            languages = "+".join(lang for lang in ("chi_sim","eng") if lang in available)
            if not languages:
                raise ValueError("Tesseract 缺少 chi_sim 或 eng 语言数据")
            for num in scanned[:OCR_LIMIT]:
                try:
                    subprocess.run([pdftoppm,"-f",str(num),"-l",str(num),"-scale-to","1800",
                                    "-png","-singlefile",str(file),prefix], capture_output=True, timeout=14, check=True)
                    content = subprocess.run([tesseract,prefix+".png","stdout","-l",languages,"--psm","6"],
                        capture_output=True, timeout=22, encoding="utf-8", errors="replace", check=True).stdout.strip()
                    if content:
                        pages.append((num, content[:24000]))
                    else:
                        failed.append(num)
                except (OSError, subprocess.SubprocessError):
                    failed.append(num)
        if len(scanned) > OCR_LIMIT or failed:
            warnings.append(f"OCR 未覆盖 {len(scanned)-min(len(scanned),OCR_LIMIT)+len(failed)} 页")
        if "chi_sim" not in languages:
            warnings.append("OCR 使用 eng，中文扫描文本需配置 chi_sim")
        return sorted(pages), warnings, "pypdf + Tesseract"

    def import_file(self, ws, path, metadata=None, *, replace_id=None):
        file = ws.path(path)
        path = file.relative_to(ws.root).as_posix()
        scope, key = str(ws.root), replace_id or legacy_key(ws, path)
        meta = metadata or {}
        category = meta.get("category", "general")
        if category not in CATEGORIES:
            raise ValueError("资料分类无效")
        model_set = device_names(str(meta.get("models", ""))) if isinstance(meta.get("models"), str) else set(meta.get("models", []))
        series = meta.get("series", "")
        series_set = set(series.split()) if isinstance(series, str) else set(series)
        series_set |= {name[:2] for name in model_set}
        if not series_set <= {"F1","F4","H7"}:
            raise ValueError("仅支持 F1、F4、H7 系列分类")
        source = {"id":key, "title":str(meta.get("title") or file.name)[:180],
                  "kind":str(meta.get("kind") or "本地文档")[:60], "path":path, "category":category,
                  "series":sorted(series_set), "models":sorted(model_set), "url":"本地工作区/"+path,
                  "scope":str(meta.get("scope") or "当前工作区")[:200],
                  "publisher":str(meta.get("publisher", ""))[:100], "version":str(meta.get("version", ""))[:80],
                  "revised":str(meta.get("revised", ""))[:50], "license":"用户工作区资料",
                  "ocr":meta.get("ocr") is True}
        rows = []
        try:
            units, warnings, extraction = self.extract(file, source["ocr"])
            for page, block in units:
                block = block.strip()
                for start in range(0, len(block), 1000):
                    passage = block[max(0,start-100):start+1000]
                    lines = passage.splitlines()
                    formula = "；".join(line.strip() for line in lines if re.search(r"=|≈|≤|≥|∑|√|∫",line))[:240]
                    locator = f"第 {page} 页" if page else f"正文字符 {max(0,start-100)+1}–{min(start+1000,len(block))}"
                    row = {"id":key+"-"+str(len(rows)), "title":source["title"], "tags":file.stem,
                           "topic":file.stem, "locator":locator, "page":page, "formula":formula, "snippet":passage}
                    if page:
                        row["preview"] = "/api/knowledge/original?id="+quote(key)+"#page="+str(page)
                    rows.append(row)
            if not rows and not warnings:
                raise ValueError("文档没有可提取正文")
            source.update(status=("partial" if warnings and rows else "ocr_pending" if warnings else "indexed"),
                          warnings=warnings, extraction=extraction, chunks=len(rows))
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            source.update(status="failed", warnings=[str(error)[:300]], chunks=0)
        with self.lock, self.state.connect() as con:
            # A failed refresh leaves prior passages available and annotates their status.
            if not rows and source["status"] in {"failed","ocr_pending"}:
                old = con.execute("SELECT COUNT(*) FROM kb_passages WHERE scope=? AND source_id=?", (scope,key)).fetchone()[0]
                if old:
                    source.update(status="stale", chunks=old)
            con.execute("INSERT OR REPLACE INTO kb_imports VALUES(?,?,?)", (scope, key, json.dumps(source,ensure_ascii=False)))
            if source["status"] != "stale":
                con.execute("DELETE FROM kb_passages WHERE scope=? AND source_id=?", (scope,key))
                con.executemany("INSERT INTO kb_passages VALUES(?,?,?,?)",
                    ((scope,key,row["id"],json.dumps(row,ensure_ascii=False)) for row in rows))
            self.cached = None
        return source

    def local_source(self, ws, id_):
        with self.lock:
            source = self.imported(ws)[0].get(id_)
        if not source:
            raise FileNotFoundError("当前工作区没有此资料")
        return source

    def rebuild(self, ws, id_):
        item = self.local_source(ws, id_)
        return self.import_file(ws, item["path"], item, replace_id=id_)

    def remove(self, ws, id_):
        item = self.local_source(ws, id_)
        scope = str(ws.root)
        with self.lock, self.state.connect() as con:
            con.execute("DELETE FROM kb_passages WHERE scope=? AND source_id=?", (scope,id_))
            con.execute("DELETE FROM kb_imports WHERE scope=? AND id=?", (scope,id_))
            con.execute("DELETE FROM cards WHERE substr(id,1,?)=? AND url=?",
                        (len(id_)+1,id_+"-",item["url"]))
            self.cached = None
        return {"removed":id_}

    def original(self, ws, id_):
        file = ws.path(self.local_source(ws, id_)["path"])
        if file.suffix.lower() != ".pdf" or not file.is_file() or file.stat().st_size > 40_000_000:
            raise FileNotFoundError("没有可预览的 PDF")
        return file
