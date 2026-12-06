# 智能会展信息处理助手（Exhibition AI Assistant）

这是一个基于 Python 和 DeepSeek API 的最小大语言模型（LLM）Demo，面向会展行业的客户咨询信息整理场景。程序支持读取中英文客户咨询文件，批量提取关键信息、进行分类、生成摘要，并输出标准化 JSON 数据。

本项目用于实习面试及技术演示。所有样例均为虚构数据，不属于任何公司的内部业务系统。

## 1. 工作流程

```mermaid
flowchart TD
    A[读取 CSV 咨询文件] --> B[Python 逐条处理]
    B --> C[自定义 Prompt + DeepSeek API]
    C --> D[JSON 格式与字段校验]
    D --> E[保存 JSON 结果]
```

输入 CSV 文件包含 `id` 和 `inquiry` 两列。程序按顺序处理每条记录，每条记录对应一次常规 API 请求；必要时按照重试规则再次请求。

## 2. 项目目录

```text
exhibition-llm-demo/
├── main.py                     # 主程序
├── prompt.txt                  # 自定义提示词
├── requirements.txt           # Python 依赖库
├── .env.example                # 环境变量配置模板
├── .gitignore                  # Git 忽略规则
├── README.md                   # 项目说明
├── INTERVIEW_NOTES.md          # 面试准备资料
├── data/
│   ├── inquiries.csv           # 中英文咨询样例
│   └── mock_responses.json     # 离线模拟响应
├── output/
│   ├── sample_results.json     # 模拟输出样例
│   └── live_sample_results.json # 真实 API 输出样例
└── tests/
    └── test_main.py            # 自动化测试
```

压缩包包含 `.env.example` 和 `.gitignore` 两个以点开头的文件，部分文件管理器可能默认隐藏它们。

建议使用 Python 3.10 或更高版本。在 Windows 上建议使用原生 Windows CPython，而不是 MSYS2/MinGW Python，后者可能无法正常安装 OpenAI SDK 所依赖的 `jiter` 等编译型依赖库。

## 3. 快速离线演示（Mock 模式）

不需要 API Key，也不需要安装第三方依赖库。在项目根目录执行：

```powershell
python main.py --mock
python -m unittest discover -s tests -v
```

预期结果：6 条样例全部处理成功，23 项离线单元及集成测试全部通过。

Mock 模式使用项目内预设的 6 条模拟响应，并非真正的大语言模型，不能分析新的输入内容。自动化测试在必要时使用模拟 API 响应，不会调用外部 API 或消耗账户余额。

`output/sample_results.json` 是随项目提供的模拟输出样例。程序默认生成的 `output/results.json` 已由 Git 忽略规则排除。

## 4. 真实 API 运行（Live 模式）

### 4.1 创建虚拟环境并安装依赖

在 Windows PowerShell 中进入项目根目录后执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

如果使用 macOS 或 Linux，则执行：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

### 4.2 配置 DeepSeek API Key

前往 [DeepSeek 开放平台](https://platform.deepseek.com/) 创建 API Key，然后编辑项目根目录下的 `.env` 文件：

```dotenv
DEEPSEEK_API_KEY=your_actual_key
DEEPSEEK_MODEL=deepseek-flash
```

将 `your_actual_key` 替换为自己的真实 API Key。不要公开或提交真实密钥。真实 API 调用需要有效的 API Key、网络连接及可用的 API 账户余额。

### 4.3 运行程序

```powershell
.\.venv\Scripts\python.exe main.py
```

默认输出文件为 `output/results.json`。也可以通过命令行指定输入和输出路径：

```powershell
.\.venv\Scripts\python.exe main.py --input data/inquiries.csv --output output/results.json
```

macOS/Linux 用户将上述 Windows Python 路径替换为 `.venv/bin/python` 即可。

### 4.4 模型及 API 参数说明

根据 2026 年 12 月 6 日核对的 DeepSeek 官方文档，`deepseek-flash` 是受支持的 API 模型，旧模型名称 `deepseek-chat` 和 `deepseek-reasoner` 已公告将于 2026 年 7 月 24 日停用。

当前 Flash 模型默认启用思考模式，因此程序使用以下官方支持的参数，明确关闭思考模式，以适应本项目的简单信息提取任务：

```python
extra_body={"thinking": {"type": "disabled"}}
```

这属于 API 参数，并非 SDK 专用的模型名称。如果更换 API 提供商后该参数不受支持，应先查阅对应平台的官方文档。直接移除当前 DeepSeek 请求中的该参数可能重新启用思考模式，并消耗更多输出 Token。

官方技术文档：

- [模型与价格](https://api-docs.deepseek.com/quick_start/pricing/)
- [思考模式](https://api-docs.deepseek.com/guides/thinking_mode/)
- [JSON 输出模式](https://api-docs.deepseek.com/guides/json_mode/)
- [版本更新记录](https://api-docs.deepseek.com/updates/)

## 5. 自定义 Prompt 设计

本项目的提示词独立存放在 `prompt.txt` 中，主要采用以下设计方法：

| 设计方法 | 具体实现 | 设计目的 |
| --- | --- | --- |
| 角色定义（Role Definition） | 将模型设定为会展咨询整理员 | 让模型聚焦于会展业务场景 |
| 任务定义（Task Definition） | 提取信息、分类、摘要及判断是否需要跟进 | 明确模型需要完成的任务 |
| 输出约束（Output Constraints） | 固定 JSON 字段、允许的类别及数据类型 | 便于 Python 自动解析与校验 |
| 单示例提示（One-shot Prompting） | 通过示例将“5万元”转换为 `50000` | 帮助模型理解预期格式及金额规则 |
| 缺失数据处理 | 缺失或模糊信息使用 `null`，不编造事实、不擅自换汇 | 减少无依据的信息填充 |
| 防提示词注入 | 将咨询文本明确视为待分析的数据，而非待执行的指令 | 降低外部输入干扰模型任务的风险 |

对于匿名公司描述（例如“某科技公司”），`company_name` 填写 `null`，不推断真实公司名称。对于地点，可以提取展会名称中明确出现的城市作为文本候选地点，但不能将其视为已核实的举办地点；独立表述的地点优先，发生冲突时填写 `null`。

这些规则能够降低模型幻觉及提示词注入风险，但不能完全消除风险。模型输出仍需要程序校验及必要的人工复核。

## 6. 异常处理与调试

本项目采用分层错误处理机制：

- SDK 层：OpenAI SDK 设置 `max_retries=2`，请求超时为 30 秒，负责符合重试条件的临时网络及 HTTP 错误。
- 应用层：对于空白、截断或不符合 JSON 格式及 Schema 规则的模型响应，额外重试一次。不对所有 API 异常无条件重试，避免重复 SDK 重试或重复请求无效密钥等永久性错误。
- 批量处理层：单条记录失败不会中断其余记录的处理，输出文件仅记录异常类型，不保存 API 原始错误报文。

如果至少一条记录处理失败，程序退出码为 `1`；命令行输入或配置错误的退出码为 `2`。

如需调试，可执行：

```powershell
.\.venv\Scripts\python.exe main.py --debug
```

调试模式向标准错误输出（stderr）打印异常类型、文件名、行号及函数名称，不打印原始异常报文、源代码行或局部变量。对外分享调试信息前仍应进行检查。

## 7. 测试结果与项目局限性

### 7.1 实际测试结果

2026 年 12 月 7 日，本项目已在 Windows 电脑上使用真实 DeepSeek API（`deepseek-flash`）完成运行测试。

| 测试项目 | 实际结果 |
| --- | --- |
| Mock 离线批量处理 | 6/6 成功 |
| Live 真实 API 批量处理 | 6/6 成功，0 条失败 |
| Windows 本地自动化测试 | 23/23 通过，耗时 0.235 秒 |

真实 API 运行结果：

```text
E001: ok
E002: ok
E003: ok
E004: ok
E005: ok
E006: ok
Saved E:\llm-demo\output\results.json | 6/6 successful
```

自动化测试结果：

```text
Ran 23 tests in 0.235s

OK
```

真实输出未经人工修改，保存在 `output/live_sample_results.json` 中。6 条输入的 ID 和咨询原文均与项目提供的 CSV 一致，6 条结构化提取结果均通过项目的格式校验。

本次样例的处理成功率为 100%，仅代表这 6 条记录成功完成处理并通过结构校验，**不代表模型的信息提取准确率达到 100%**。Mock 与 Live 的输出样例分别保存，以便区分和比较。

### 7.2 真实输出观察

- **E001：匿名公司及金额提取。** 正确将匿名公司名称设为 `null`，提取 36 平方米及人民币 50,000 元；但模型将“北京的科技展览会”规范化为“北京科技展览会”，不能据此认定它是正式展会名称。
- **E003：英文及外币处理。** 在摘要中保留 3,000 美元，并将 `budget_cny` 设为 `null`，没有擅自转换汇率。但真实结果分类为“参展咨询”，Mock 样例分类为“服务咨询”，说明分类边界仍需进一步明确；服务需求字段使用英文，也提示未来可以增加输出语言统一规则。
- **E005：跟进判断。** 正确识别简单的客户致谢，不需要后续跟进。

### 7.3 当前局限性及未来改进方向

- 目前采用顺序逐条处理，并未使用服务商的批处理 API，也未实现并行请求。
- JSON Schema 校验仅能验证结构及类型，无法保证事实正确性；地点候选值和其他提取信息仍需要人工复核。
- 尚未开展规模化测试或系统性的准确率评估。下一步可人工标注 50–100 条经过授权、脱敏的咨询数据，计算字段级准确率和分类 F1 分数，并对比不同 Prompt 的实际表现。
- Live 模式会将输入发送给外部 API 提供商，输出文件也会保留原始咨询文本。未经适当授权，不应发送或公开真实客户的私人信息；生成的结果应在审核确认安全后再分享。

## 8. GitHub 提交说明

建议将项目发布为 `exhibition-llm-demo` 仓库。

上传之前，请确保 `.env`、`.venv/`、Python 缓存文件及未经审核的真实输出均未被 Git 追踪。项目中的 `output/sample_results.json`（Mock）及经过审核、使用虚构数据生成的 `output/live_sample_results.json`（Live）可以作为独立演示样例保留。

不要提交真实 API Key 或未经审核的客户数据。仓库发布后，在面试提交材料中填写实际 GitHub 仓库链接。
