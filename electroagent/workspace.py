import difflib
import hashlib
import os
from pathlib import Path
import shutil
import tempfile
from threading import RLock

LIMIT = 200_000
SKIP = {".git", ".local", ".venv", "__pycache__", "node_modules", "objects", "listings"}
TEXT = {".c", ".h", ".cpp", ".hpp", ".py", ".md", ".json", ".yaml", ".yml", ".xml",
        ".csv", ".txt", ".uvprojx", ".uvoptx", ".ioc", ".s", ".ld", ".sct", ".cir",
        ".net", ".log", ".pdf", ".ini"}

def atomic(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        tmp = Path(file.name)
        file.write(value)
        file.flush()
        os.fsync(file.fileno())
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)

class Workspace:
    def __init__(self, root, backup):
        self.root = Path(root).resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError("工作区必须为目录")
        self.backup = Path(backup)
        self.backup.mkdir(parents=True, exist_ok=True)
        self.lock = RLock()

    def path(self, name):
        p = Path(name)
        if p.is_absolute() or p.drive or any(
            x in {".."} or x.lower() in SKIP or x.startswith(".") or ":" in x or x.endswith((" ", "."))
            for x in p.parts
        ):
            raise ValueError("仅允许工作区内的普通相对路径")
        raw = self.root / p
        for ancestor in [raw, *raw.parents]:
            if ancestor == self.root:
                break
            if ancestor.is_symlink() or getattr(ancestor, "is_junction", lambda: False)():
                raise ValueError("工作区禁止通过链接或联接访问")
        real = raw.resolve()
        if not real.is_relative_to(self.root):
            raise ValueError("路径越界")
        if raw.exists() and raw.is_file() and raw.stat().st_nlink > 1:
            raise ValueError("工作区禁止访问硬链接文件")
        return real

    def files(self, ext=None):
        found = []
        for folder, dirs, files in os.walk(self.root):
            dirs[:] = sorted(d for d in dirs if d.lower() not in SKIP and not d.startswith("."))
            dirs[:] = [d for d in dirs if not Path(folder, d).is_symlink()
                       and not getattr(Path(folder, d), "is_junction", lambda: False)()]
            for name in sorted(files):
                path = Path(folder, name)
                if path.suffix.lower() in TEXT and not name.startswith(".") and (not ext or path.suffix.lower() == ext):
                    found.append(path.relative_to(self.root).as_posix())
                    if len(found) >= 2000:
                        return found
        return found

    def read(self, path, start=1, end=400):
        file = self.path(path)
        if file.suffix.lower() not in TEXT or not file.is_file():
            raise ValueError("文件不存在或类型不受支持")
        if file.stat().st_size > (8_000_000 if file.suffix.lower() == ".pdf" else LIMIT):
            raise ValueError("文件超过读取上限")
        if file.suffix.lower() == ".pdf":
            from pypdf import PdfReader
            lines = [f"第 {i+1} 页\n{p.extract_text() or ''}" for i, p in enumerate(PdfReader(file).pages[:40])]
        else:
            lines = file.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        if not 1 <= start <= end or end - start >= 400:
            raise ValueError("行范围无效，至多 400 行")
        return {"path":path,"size":file.stat().st_size,"total":len(lines),
                "first":start,"content":"\n".join(lines[start-1:end])[:24000]}

    def search(self, query):
        if not query.strip():
            raise ValueError("请输入关键词")
        rows = []
        for p in self.files():
            if p.lower().endswith(".pdf"):
                continue
            try:
                item = self.read(p)
            except (ValueError, OSError):
                continue
            key = query.lower()
            for i, line in enumerate(item["content"].splitlines(),1):
                if key in line.lower():
                    rows.append({"path":p,"line":i,"text":line[:200]})
                if len(rows) == 30:
                    return rows
            if key in p.lower():
                rows.append({"path":p,"line":None,"text":"文件名命中"})
            if len(rows) >= 30:
                break
        return rows

    def edit(self, path, content, expected=None, match=None):
        if len(content.encode()) > LIMIT:
            raise ValueError("文本超过保存上限")
        with self.lock:
            file = self.path(path)
            if file.suffix.lower() not in TEXT - {".pdf"}:
                raise ValueError("文件类型不可写")
            if file.exists() and file.stat().st_size > LIMIT:
                raise ValueError("目标文件超过写入上限")
            old = file.read_bytes() if file.exists() else None
            if old is not None:
                digest = hashlib.sha256(old).hexdigest()
                if expected is not None and expected != digest:
                    raise ValueError("文件已变更，请重新读取")
                before = old.decode("utf-8-sig")
                if match is not None:
                    if before.count(match) != 1:
                        raise ValueError("旧文本须唯一命中")
                    content = before.replace(match,content,1)
                atomic(self.backup / (digest+".bak"),old)
            else:
                if expected is not None or match is not None:
                    raise ValueError("目标文件不存在")
                before = ""
                digest = None
            file.parent.mkdir(parents=True,exist_ok=True)
            atomic(file,content.encode())
            return {"path":path,"previous_sha256":digest,"sha256":hashlib.sha256(content.encode()).hexdigest(),
                    "diff":"".join(difflib.unified_diff(before.splitlines(True),content.splitlines(True),
                                                       "原文件","新文件"))[:12000]}

    def transfer(self, path, destination, move=False):
        with self.lock:
            src, dst = self.path(path), self.path(destination)
            if not src.is_file() or dst.exists() or dst.suffix.lower() not in TEXT or src.suffix.lower() not in TEXT:
                raise ValueError("仅操作受支持的文件，且目标须为空")
            if src.stat().st_size > 8_000_000:
                raise ValueError("文件超过转移上限")
            dst.parent.mkdir(parents=True, exist_ok=True)
            if move:
                src.rename(dst)
            else:
                shutil.copyfile(src,dst)
            return {"path":path,"destination":destination,"move":move}

    def restore(self, path, digest):
        if len(digest) != 64 or not all(c in "0123456789abcdef" for c in digest):
            raise ValueError("备份摘要无效")
        return self.edit(path,(self.backup/(digest+".bak")).read_text(encoding="utf-8-sig"))
