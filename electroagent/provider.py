import ctypes
from ctypes import wintypes
import hashlib
import json
from pathlib import Path
from threading import RLock
import os
import urllib.request
import urllib.error
from urllib.parse import urlsplit
from .workspace import atomic

DEFAULT={"provider":"DeepSeek","base_url":"https://api.deepseek.com","model":"deepseek-flash",
         "timeout":30,"max_tokens":2300,"context_chars":42000,"temperature":0.15,
         "vision_model":"deepseek-flash","keil":"","eda":"","eda_session":""}

class Blob(ctypes.Structure):
    _fields_=[("size",wintypes.DWORD),("ptr",ctypes.POINTER(ctypes.c_ubyte))]

def dpapi(value, protect):
    if os.name!="nt":
        raise ValueError("密钥持久化需要 Windows DPAPI")
    data=(ctypes.c_ubyte*len(value)).from_buffer_copy(value)
    original=Blob(len(value),ctypes.cast(data,ctypes.POINTER(ctypes.c_ubyte)))
    output=Blob()
    crypt=ctypes.windll.crypt32
    fn=crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    if not fn(ctypes.byref(original),None,None,None,None,1,ctypes.byref(output)):
        raise ValueError("Windows DPAPI 操作失败")
    try:
        return ctypes.string_at(output.ptr,output.size)
    finally:
        release=ctypes.windll.kernel32.LocalFree
        release.argtypes=[wintypes.HLOCAL]
        release.restype=wintypes.HLOCAL
        release(output.ptr)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        return None

class Provider:
    def __init__(self,state):
        self.state=state
        self.lock=RLock()
        local=Path(__file__).resolve().parents[1]/".local"
        folder=state.folder.resolve()
        # Custom --state instances (including tests) never inherit personal credentials.
        self.store=folder/"credentials"
        if os.getenv("LOCALAPPDATA") and folder in (local,local/"live"):
            profile="default" if folder==local else "live"
            self.store=Path(os.environ["LOCALAPPDATA"])/"ElectroAgent"/"credentials"/profile
        self.legacy=folder/"provider.dpapi"
        self._migrate()

    def _destination(self,c):
        return json.dumps([c["provider"],c["base_url"].rstrip("/")],ensure_ascii=False).encode()

    def _path(self,c):
        return self.store/(hashlib.sha256(self._destination(c)).hexdigest()+".dpapi")

    def _save(self,c,key):
        protected=dpapi(self._destination(c)+b"\n"+key,True)
        self.store.mkdir(parents=True,exist_ok=True)
        atomic(self._path(c),protected)

    def _read(self,c):
        data=dpapi(self._path(c).read_bytes(),False)
        destination,_,key=data.partition(b"\n")
        if destination!=self._destination(c) or not key:
            raise ValueError("密钥与服务地址不匹配")
        return key.decode("ascii")

    def _migrate(self):
        if not self.legacy.is_file():
            return
        c=self.config()
        try:
            original=dpapi(self.legacy.read_bytes(),False)
            if not self._path(c).exists():
                self._save(c,original)
            if self._read(c).encode("ascii")==original:
                self.legacy.unlink()
        except (ValueError,OSError):
            # Leave inaccessible legacy data intact. Never assume it is usable.
            return

    def config(self):
        return DEFAULT|self.state.get("config",{})

    def public(self):
        with self.lock:
            c=self.config()
            try:
                self._read(c)
            except FileNotFoundError:
                return c|{"has_key":False,"key_error":self.legacy.exists()}
            except (ValueError,OSError):
                return c|{"has_key":False,"key_error":True}
            return c|{"has_key":True,"key_error":False}

    def configure(self, inputs):
        with self.lock:
            return self._configure(inputs)

    def _configure(self, inputs):
        config=self.config()
        for key in DEFAULT:
            if key in inputs:
                config[key]=inputs[key]
        if not isinstance(config["base_url"],str) or any(
                ch.isspace() or not ch.isprintable() for ch in config["base_url"]):
            raise ValueError("服务地址格式不正确")
        parts=urlsplit(config["base_url"])
        if not parts.hostname or parts.username or parts.password or parts.query or parts.fragment or (
            parts.scheme!="https" and not (parts.scheme=="http" and parts.hostname in {"127.0.0.1","localhost"})):
            raise ValueError("Base URL 需要 HTTPS，HTTP 仅限本机")
        if config["provider"] not in {"DeepSeek","OpenAI 兼容"}:
            raise ValueError("需要选择受支持的 API Provider")
        if config["provider"]=="DeepSeek" and config["base_url"].rstrip("/")!="https://api.deepseek.com":
            raise ValueError("DeepSeek Provider 使用官方地址，第三方服务请选择 OpenAI 兼容")
        if not (5 <= config["timeout"] <= 90 and 128 <= config["max_tokens"] <= 8192 and
                8000 <= config["context_chars"] <= 100000 and 0 <= config["temperature"] <= 2):
            raise ValueError("请求超时、上下文长度、输出长度或温度超出范围")
        for key in ("model","vision_model","keil","eda","eda_session"):
            if not isinstance(config[key],str) or len(config[key])>512:
                raise ValueError("模型和工具配置须为短文本")
        if not config["model"].strip():
            raise ValueError("模型名称不能为空")
        if not isinstance(inputs.get("key",""),str):
            raise ValueError("API Key 必须为文本")
        key=inputs.get("key","").strip()
        if key and inputs.get("clear_key"):
            raise ValueError("请单独执行清除密钥")
        if self.legacy.exists() and self._destination(config)!=self._destination(self.config()):
            raise ValueError("原密钥无法迁移，切换服务前请在原地址更新或清除密钥")
        if key:
            if len(key)>4096 or not key.isascii() or not key.isprintable() or any(ch.isspace() for ch in key):
                raise ValueError("API Key 格式不正确")
            self._save(config,key.encode("ascii"))
        if inputs.get("clear_key"):
            self._path(config).unlink(missing_ok=True)
        if key or inputs.get("clear_key"):
            self.legacy.unlink(missing_ok=True)
        self.state.put("config",config)
        return self.public()

    def request(self, messages, schemas=None, choice="auto", vision=False):
        with self.lock:
            c=self.config()
            try:
                key=self._read(c)
            except (ValueError,OSError):
                raise ValueError("请在设置中确认当前服务的 API Key") from None
        payload={"model":c["vision_model"] if vision else c["model"],"messages":messages,
                 "max_tokens":c["max_tokens"],"temperature":c["temperature"],"stream":False}
        if c["provider"]=="DeepSeek":
            payload["thinking"]={"type":"disabled"}
        if schemas:
            payload.update(tools=schemas,tool_choice=choice)
        req=urllib.request.Request(c["base_url"].rstrip("/")+"/chat/completions",
                                   data=json.dumps(payload,ensure_ascii=False).encode(),
                                   headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"})
        for attempt in range(2):
            try:
                with urllib.request.build_opener(NoRedirect()).open(req,timeout=c["timeout"]) as response:
                    data=json.loads(response.read(1_500_000))
                break
            except urllib.error.HTTPError as error:
                if attempt == 0 and error.code in {502, 503, 504}:
                    error.close()
                    continue
                error.close()
                raise ValueError(f"模型接口返回 HTTP {error.code}，请检查模型名称、凭据和额度") from None
            except (OSError, urllib.error.URLError) as error:
                if attempt == 0:
                    continue
                raise ValueError(f"模型请求失败（{type(error).__name__}）") from None
        message=data["choices"][0]["message"]
        # Preserve only protocol-required, public fields for subsequent requests.
        return {k:message[k] for k in ("role","content","tool_calls") if k in message}

    def test(self):
        schema={"type":"function","function":{"name":"verify_echo","description":"Return supplied integer",
                 "parameters":{"type":"object","properties":{"value":{"type":"integer"}},"required":["value"]}}}
        msg=self.request([{"role":"user","content":"请调用 verify_echo 工具并使用整数 42。"}],[schema])
        calls=msg.get("tool_calls") or []
        correct=any(c["function"]["name"]=="verify_echo" and
                    json.loads(c["function"]["arguments"])=={"value":42} for c in calls)
        return {"model":self.config()["model"],"reachable":True,"tool_call":correct}
