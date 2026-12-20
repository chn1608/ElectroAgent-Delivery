# ElectroAgent

本地电子电路分析与嵌入式工程辅助工作台。浏览器提供电路画布、工具回执、知识检索和工程文件入口。离线模式使用规则执行常见任务，模型模式通过配置的 API 选择工具。

## 快速开始

建议使用 Windows 11 64 位和 Python 3.11 或更新版本。开发验证环境为 Windows 11 家庭版 64 位，构建 26200，Python 3.14.6。其他操作系统尚未验证。Windows DPAPI 凭据功能需要 Windows。

在 PowerShell 中进入仓库目录，执行以下命令。虚拟环境中的 Python 可以直接使用，无需调整执行策略。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/install_circuitjs.py
.\.venv\Scripts\python.exe -m electroagent --port 8765
```

打开 http://127.0.0.1:8765 。首次安装需联网下载 Python 依赖和 CircuitJS 资源。仿真资源由安装脚本从发布者离线包提取，源码仓库不包含该资源。离线安装时使用 `scripts/install_circuitjs.py --archive ZIP路径`。

## 功能与依赖

| 功能 | 克隆后所需条件 |
| --- | --- |
| 公式计算、内置知识检索、工作区文本读写、工程静态分析 | 安装 Python 依赖并启动服务即可使用离线模式 |
| 电路画布与采样 | 先安装 CircuitJS 资源，使用支持 JavaScript 的现代浏览器 |
| 模型工具调用与图像分析 | 配置兼容 API 地址、模型、个人密钥及可访问的网络。图像分析需要支持图像输入的模型 |
| Keil 工程构建 | 安装 Keil MDK-Arm、对应设备包及编译器，配置 UV4.exe。仅解析工程文件无需启动 Keil |
| 嘉立创原理图生成与导出 | 安装嘉立创 EDA 专业版，配置 lceda-pro.exe，开启独立 CLI 会话并填写会话 ID。访问器件库需要网络 |
| 扫描 PDF 识别 | 安装 Poppler、Tesseract 及 chi_sim、eng 语言数据，并将 pdftoppm 和 tesseract 加入 PATH。文字 PDF 使用 pypdf |

Keil 验证版本为 µVision 5.24a，嘉立创 EDA 专业版为 4.1.78。其他版本的 CLI 或 API 行为可能不同。EDA 原理图可在关联 PCB 中通过专业版导入变更，PCB 布线、规则检查和制造文件需在 EDA 中继续完成。

## 入门实验

选择离线模式，输入“创建 10kΩ、100nF、1kHz 的 RC 低通电路并计算截止频率”。核对画布接线，选取电容端为输出并保存读数。将电阻改为 20 kΩ 后再次采样，比较理论截止频率和输出幅值。工具回执提供参数、修订号和实际执行状态。

## 模型与外部工具

在设置页填写服务地址和模型。Windows 使用当前账户的 DPAPI 加密保存密钥，服务商与地址分别关联凭据。不要提交密钥、状态数据库或本机缓存。

嘉立创专业版可使用 `lceda-pro session list` 查看会话。需要独立会话时执行 `lceda-pro open --headless true`，将返回的 sessionId 填入设置。结束后使用 `lceda-pro session close --session 会话ID --destroy true` 关闭自行创建的会话。Keil 和 EDA 的实际执行需在界面确认。

## 项目结构

- `electroagent/` 后端、工具调度、仿真与外部程序适配
- `frontend/` 浏览器工作台
- `knowledge_base/` 知识卡片与来源索引
- `examples/` STM32 工程和硬件映射样例
- `scripts/` 仿真资源安装脚本
- `tests/` 自动化测试

## 验证

运行 `python -m unittest tests.revision tests.credentials tests.evidence tests.knowledge`。运行 `python -m tests.acceptance` 可执行本地验收，结果默认写入 .local/test-results。浏览器测试另需安装 Playwright 并配置 EA_PLAYWRIGHT 和 EA_EDGE。实时模型测试会调用配置的服务并可能产生费用。

第三方许可和资源来源见 [许可说明](docs/THIRD_PARTY_LICENSES.md)。
