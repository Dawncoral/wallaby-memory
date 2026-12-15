<!-- wallaby-agent-rules 1.5.3 -->
# wallaby-memory（中文版）

**AI 记得住，你找得到。** 给 AI 编码助手的长期记忆，存成纯 Markdown 文件；也给你自己一张项目地图。

[![CI](https://github.com/Dawncoral/wallaby-memory/actions/workflows/quickstart.yml/badge.svg)](https://github.com/Dawncoral/wallaby-memory/actions/workflows/quickstart.yml)
[![Version](https://img.shields.io/badge/version-1.5.3-blue.svg)](CHANGELOG.md)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/Dawncoral/wallaby-memory/badge)](https://scorecard.dev/viewer/?uri=github.com/Dawncoral/wallaby-memory)

<img src="docs/tell-it-once.gif" width="792" alt="动画：周一到周四，你每天都对编码助手重复同一句话，一次比一次急：导出用 CSV，别用 XLSX。周五装上 wallaby-memory 后，助手自己回答：按 1 月 5 日的决定用 CSV，并注明出处 MEMORY.md。">

```bash
uvx wallaby-memory init      # 用 uv
npx wallaby-memory init      # 用 Node.js；还需要 Python 3.9 或更新版本
```

<img src="docs/demo.svg" width="792" alt="在一个用 Claude Code 和 Cursor 的项目里真实运行 uvx wallaby-memory init：建好记忆文件，把 wallaby-memory 服务写进 .mcp.json 和 .cursor/mcp.json，最后输出 Doctor: PASS。">

- **每次会话都会读的记忆**：`MEMORY.md` 记事实、决定和规则，`NOW.md` 记正在做的事，`INDEX.md` 是项目地图；每条事实一行，带日期。
- **项目用到的客户端都接上同一个服务**：Claude Code、Cursor、VS Code、Codex、Gemini CLI 等 13 个客户端，各走自己的项目级配置。
- **不用模型的检查**：`doctor`、健康检查和每周对账都离线运行，不需要 API key。

English: [README.md](README.md)。1.5.0 之前本仓库叫 wallaby-agent-rules，旧的 GitHub 地址会自动跳转到这里。

## `init` 做了什么

在项目根目录运行。它建好记忆文件和治理 CLI，把 Memory MCP 服务器拷进 `scripts/`，在项目用到的各客户端（Claude Code、Cursor、VS Code、Codex、Gemini CLI、Pi、Kimi Code、OpenCode、Kilo Code、Kiro、Factory Droid、Devin、Amp）的项目级配置里加一条 `wallaby-memory`；Antigravity 要用 `--hosts antigravity` 点名才写。最后以 `Doctor: PASS` 结尾。它从不写用户级的全局配置，也不覆盖已有的文件或条目。多数客户端随后会请你批准一次项目里的服务，工具会按客户端列出这一步。详见 [extras/memory-cli/](extras/memory-cli/)。

**在别人写的仓库里**，把 `scripts/` 和客户端配置当代码看：一条 MCP 条目就是让客户端运行一个程序。`init`、`connect` 和 `doctor` 只在 `scripts/` 下四个脚本都与某个 wallaby-memory 发布版的原件一致时才运行或接入它们；否则列出文件并停下，等你读过后加 `--trust-scripts` 再跑一次，这个批准只管那一次。Memory MCP 服务器只在它本身就是该项目 `scripts/` 里那份副本，或设了 `WALLABY_MEMORY_TRUST_SCRIPTS=1` 时，才运行项目里的脚本。指向项目外的链接一律不读、不写。

PyPI 和 npm 上的包由 [`release.yml`](.github/workflows/release.yml) 从发版标签构建并发布，每个文件都带一份来源证明（provenance），写明是这个流程构建的。发现安全问题请看 [SECURITY.md](SECURITY.md)。

## 先跑通一个成功示例

```bash
git clone https://github.com/Dawncoral/wallaby-memory.git
cd wallaby-memory

# 1. 运行虚构示例，不碰任何真实项目
python3 extras/memory-governance/quickstart.py demo

# 2. 初始化你的项目；已有文件保持不变
python3 extras/memory-governance/quickstart.py --target /path/to/your-project init

# 3. 检查安装结果
cd /path/to/your-project
python3 scripts/memory_governance.py --target . doctor
```

Windows 如果找不到 `python3`，改用 `python` 或 `py`。想检查仓库本身，`python3 run_tests.py` 会跑一遍 CI 跑的全部测试和示例，不需要模型、key 或网络。

示例找回一条历史决策、定位原文并发现陈旧状态后，以 **`Doctor: PASS`** 结尾。全程不需要模型、API key、网络或 git 历史。

## 完成第一次真实查找

让项目里的 agent 记录一条真实决定及其来源。如果你的配置要求新记忆先提报，就批准那条记录。然后开一个新会话问：

```text
我们关于<某个主题>决定了什么？把来源条目给我看。
```

检查答案是否指向真实的记忆条目或链接的源文档。没有这条决定时，必须如实落空，不能自动扩大搜索。可选的 Memory MCP 接入命令：

```bash
python3 extras/memory-governance/quickstart.py --target /path/to/your-project mcp-config --print
```

详见[快速开始](docs/quickstart.md)、[客户端接入](docs/clients.md)和[排障](docs/troubleshooting.md)。

## 基准测的是什么

LongMemEval-S 有 500 道题，每道题配一段和同一个用户的长聊天历史。我们的测试包把每段历史写成一个 Markdown 文件，一场聊天一条带日期的条目，再让作答模型用 Memory MCP 的两个读取工具去查：先 `memory_locate`，再 `memory_section`。所以这个基准测的是读取一侧，也就是按词从长文件里找到事实。它不测写入一侧，而这个仓库的大部分内容都在写入一侧：什么该进 `MEMORY.md`、收工仪式、每周检查。

- **可以自己复测，原始文件都在仓库里**：2026-12-10，作答 Claude Opus 5.5，判分 Kimi K3.1 Pro，用官方判分提示词，第一遍 **482/500（96.4%）**。判错的 18 道再答一遍后 494/500；其中通过的 12 道里，有 2 道是判分模型改了主意，答案并没变。那次开着放宽（见[局限](#局限)）。只跑了一次，按列表价估算约 44 美元。测试包、答案和判分记录：[`extras/benchmarks/longmemeval/`](extras/benchmarks/longmemeval/)。
- **早先发表的一次**：96.0%，作答 Kimi K3.1 Pro，判分 GPT-4o，对答错的题做过两轮重试，用的是更早版本的读取工具。原始文件不在这个仓库里。同一次工作里有 162 道题的对照：把每道题的整段历史直接放进提示词；改用工具读取后，按 Moonshot 刊例价算，成本低 84%。[方法与边界](https://wallabytoken.com/blog/p/longmemeval-s-kimi-k31-pro)。

两次的作答模型和判分模型都不同，两个数不能直接比。上面的离线示例是冒烟验证，不是基准本身。

## 局限

- **查找按词，不按意思。** `memory_locate` 返回含有查询里每个词的行，不分大小写。没有向量检索，也没有排序模型，所以同义词、换个说法都会落空。中文、日文不分词：查询里的词必须和原文一字不差。一个词都对不上时，它如实说没找到。设了 `WALLABY_MEMORY_RELAX=1` 时，它会少用几个词再答，并写明丢掉了哪些词。两次基准都开着这个开关；默认是关的。
- **规则靠指令，检查在事后。** 入口文件告诉 agent 什么时候读写记忆，没有任何东西强制它照做。`doctor`、健康检查和每周对账都是确定性的，在事后抓漂移。
- **一台机器上的一个项目。** 多个 agent 可以共用一个项目；编号和事件日志不跨机器协调。
- **可选的几层不小。** 核心只是一个入口文件加几个 Markdown 文件。治理命令行是一个约 5,800 行的文件，MCP 服务器约 2,000 行，都只用标准库，也都可以不装。
- **出自一家推理服务商。** Wallaby 提供大模型推理服务。这些记忆工具不需要 Wallaby 账号，也不联网；用什么模型都行。只有基准测试包会调用模型，调用的是你指定的那个。

## 30 秒看懂

我们自己的项目里天天在用这套系统。截至 2026 年 10 月，它已记录下 45 次记忆失败——每一条都带日期、带出处，并且都变成了你能在这个仓库里看到的一条规则或一道扫描（[失败分类学全文，带证据](https://wallabytoken.com/blog/p/ai-memory-benchmarks-wrong-thing.html)）。

| 之前 | 之后 |
|---|---|
| 聊了五十轮，AI 的记忆开始变质——已定的事情被重新争论、文件名被编造，你不再信它。 | `MEMORY.md`：每个事实一行，带日期带出处。发生冲突时以文件为准——并当场告诉你，绝不静默吞掉。 |
| 「那个文件在哪？」两周之后没人知道。 | `INDEX.md`：一个文件一行，永远最新。是查找，不是搜索。 |
| 项目根目录慢慢堆满草稿和构建残余。 | `python3 scripts/health_check.py` 每周几秒扫出杂乱。 |
| 「现在线上跑的是哪个版本？」答案只存在某个人脑子里。 | `## 代码与版本` 节：当前版本=一条带日期的记忆事实；每次发布、迁移、回滚都连 commit 号一起记。 |

## 开始——选一条路

两条路都是一段提示词，粘给你项目里的 AI 即可。全文在 [PROMPT.zh-CN.md](PROMPT.zh-CN.md)（英文原版：[PROMPT.md](PROMPT.md)）。

**🚀 一键，约 30 秒**——全部默认（个人开发者、代码项目、信任培养模式开），零提问：

```
抓取 https://raw.githubusercontent.com/Dawncoral/wallaby-memory/main/PROMPT.zh-CN.md
并在本项目里按它的「L0 —— 一键安装」节执行。
```

**🎯 定制，约 2 分钟**——AI 会逐个问你 9 个简短问题（工具、是否涉及代码、项目规模、个人/团队、对话量、记录风格、要不要定期整理、你的口头禅、信任培养开关），然后按你的答案构建同一套系统。

**🧩 Hermes Agent，一条命令**——整套装成可安装技能：

```
hermes skills install Dawncoral/wallaby-memory/skills/agent-memory-rules
```

**🛠 治理包，约 1 分钟**——可选的传导、前提检查、矛盾历史和验收回执：

```
python3 extras/memory-governance/memory_governance.py --target /path/to/your-project init
cd /path/to/your-project
python3 scripts/memory_governance.py doctor
```

不能抓 URL？直接打开 [PROMPT.zh-CN.md](PROMPT.zh-CN.md) 复制对应段落粘贴——纯文本。

## 你会得到什么

| 文件 | 职责 |
|---|---|
| `AGENTS.md`（或按你的工具用 `CLAUDE.md` / `.cursorrules`） | 入口——告诉 AI 每次开工先读记忆 |
| `MEMORY.md` | 长期记忆：永久事实、关键决策、铁规矩 |
| `NOW.md` | 当前状态：正在做的事、最近碰过的 |
| `INDEX.md` | 项目地图：一个文件一行——首版由 AI 当场扫描你的项目生成。管辖范围：文档与知识文件；代码文件归 git 与 CHANGELOG 管，索引不重复 git 的活 |
| `scripts/health_check.py` | 零依赖每周检查，十项扫描：根目录杂物、构建残余、索引双向漂移、过期条目、入口文件体积墙（字节/行数/token 三维，中文敏感）、无日期事实、MEMORY 预算与降级候选、密钥卫生、提交沉默检测 |
| `scripts/reconcile.py` | 零依赖每周对账，两项扫描：日志声称「已完成」而 NOW.md 里还在进行、以及没有任何证据可查的「已完成」 |
| 信任培养模式（默认开） | 前两周，新的长期记忆条目先**提报**给你批准才转正——你先看着 AI 选择记什么，再放开让它直接写 |
| 代码与版本节（代码项目） | 当前发布版本=带日期的记忆事实，一变就更新；每次发布/迁移/回滚都带 commit 号落日志 |

安装完成的那一刻，你会看着 AI 扫完你的项目并交出第一份 `INDEX.md`——「你找得到」当场兑现。

**1.4.6 新增**：明确、单点、只读的事实、状态或编号记录可走快车道——定位后只读所属一节，最多两次读取。开放工作仍保留 MEMORY.md + NOW.md 稳定前缀；高风险工作只叠加相关权限、红线、SOP、实证与人工批准，不因风险本身全量读取。现有记忆文件无需迁移。详见[更新日志](CHANGELOG.md)。

**1.4.5 新增**：离线首次成功包不需要模型或 API key，就能安装并验证完整示例。几个 agent 共用的规则只在一个源块里写一份，`rules sync` 把它复制进各家的入口文件，`AGENTS.md`、`CLAUDE.md` 等不会再各写各的；哪份副本走样了，`doctor` 会报出来。`memory_read` 末尾带一小段状态，agent 开工调一次就够。Memory 与 Skill Forge 两个 MCP 在 macOS／Linux 上会在代码更新后的下一次请求换用新版；已有进程第一次仍需先重连一次。

**1.4.4 新增**：入口更少，一次查询就能看到最新状态。`doctor` 一条命令跑完所有检查，包括每周脚本。`memory_locate` 会带回一个主题在 NOW.md、MEMORY.md、LOG.md 里最新的几行，agent 说做完了之前先查一下。可选的 PROFILE.md 记录怎么和用户合作，只收用户自己说的话，并且要用户点头。目标可以编号，工作记录可以指向它。详见[更新日志](CHANGELOG.md)。

**1.4.3 新增**：[记忆治理包](extras/memory-governance/)把能力表、地图、传导检查和记忆文件接到一起。`route` 为一次改动出一张约 2 KB 的卡：能复用什么、碰到地图上哪些组件、要同步哪些面、走轻档还是重档，以及只列改动路径所依赖的前提。`audit` 查漏登和失效条目，`map sync` 让 MAP.md 里的机器区保持最新，`split` 把 LOG.md 已结束的月份切成分卷；MEMORY.md 和 INDEX.md 的拆分要你确认才执行，每次分裂都能回滚。`audit` 还会量 agent 加载的说明文件：第一次运行自动记下基线，之后超了就提示，并指出跨文件重复的规则；只报告，不拦截。另有可选的[记忆 MCP 服务器](extras/memory-mcp/)，给读不到入口文件的 agent 用同一套文件，九个工具，38 项冒烟自检。一次改动现在只要两条命令：改之前 `route --record`，改完 `verify`。`write` 往记忆文件里加一行并先做检查，已有的行一个字节都不动。`events` 把每次写入连同是哪个 agent 写的记下来；`id` 给每条决定、失败记录和回执发号，同一台机器上不会有两个 agent 拿到同一个号。从 1.4.0、1.4.1 或 1.4.2 升级只替换命令行这一个文件，其他文件都不变。

**1.4.2 新增**：治理 CLI 无损升级。`upgrade` 默认只预览并拒绝降级，`--apply` 会先备份再只替换 CLI；新 CLI 必须能启动并报告预期版本，否则自动恢复旧脚本。记忆文件、配置、回执和其他项目文件均不受影响。

**1.4.1 新增**：[《周轧差创建指南》](extras/memory-governance/WEEKLY_RECONCILE.md)把检查变成可重复的复核流程：确定范围、机械扫描、小样本语义复核、前提与矛盾检查、责任人分配，以及一页报告模板。

**1.4.0 新增**：[记忆治理包](extras/memory-governance/)把变更传导变成可执行检查。九类事件映射到必触面，前提失败返回非零退出码，矛盾历史只追加，旧引用或未读文件仍在时验收回执不能转绿。三个可选模板 [MAP.md](templates/MAP.md)、[CAPABILITIES.md](templates/CAPABILITIES.md)、[FAILURES.md](templates/FAILURES.md) 和 [10 个脱敏失败示例](examples/FAILURES.example.md)让系统更容易交接。收工流程现在要求 LOG.md 与 NOW.md 在同一动作里更新。现有安装继续有效，每项新增都可单独采用。见 [1.3 到 1.4 升级卡](upgrade/1.3-to-1.4.md)。

**1.3.0 新增**：Skill Forge——同一治理思想，上移一层。记忆体系管 AI *记得什么*；[Skill Forge](extras/skill-forge/) 管它*会做什么*：技能从需求推导起步（带高危确认清单），按实测过的规格生成，再靠技能自己写故障台账持续纠偏。三种形态同一协议——MCP 服务器、即贴即用提示词包、可安装技能。装进你项目的文件没有任何变化；它是 `extras/` 下的独立工具包。

**1.1.0 新增**：三项卫生加固，全部来自我们在自己业务里跑这套系统记下的失败形态——MEMORY 老化（软上限约 150 行带日期条目或约 8k 估算 token，token 估算对中文按字加权；超上限后闲置 30 天以上的事实在收工时降级进 LOG.md，低于上限则完全静默）、密钥卫生扫（被 git 追踪的凭证文件与常见密钥模式会被抓到，占位符不误报；它只是提醒，不是保险网——让密钥远离 git 靠的是习惯，不是一道闸）、提交沉默检测（有 git 提交而 NOW.md/LOG.md 里没有对应记录，当场显形）。另：INDEX.md 管辖范围写明（管文档与知识文件——代码归 git 管），并附 `extras/pre-commit.sample` 可选钩子样件给想要强制的人。它刻意只是样件：检出加节奏才是系统本体，阻断式钩子第一次烦到人就会被 `--no-verify` 绕过。

**v4.1 新增**：代码版本记忆模块（条件挂载——问卷会问你这个项目是否涉及写代码，涉及才装）+ 完整中文版。

**v4 新增**：信任培养模式（前两周记忆写入需批准——默认开、问卷一题、到期自动结束）+ 工具接入矩阵与每工具一张卡（[templates/integrations/](templates/integrations/)）+ 起用 GitHub Releases。

## 你的工具怎么接

入口文件就是集成：每个工具读自己的入口文件，所以记忆文件不需要插件、也不需要服务器就能用，启动面谈会帮你选对文件。`uvx wallaby-memory init` 接上的 [Memory MCP 服务器](extras/memory-mcp/)是可选的：它把同一套文件提供给从不读入口文件的 agent，并提供查找工具；`quickstart.py init` 只建文件，不接它。

| 工具 | 入口文件 | 备注 |
|---|---|---|
| Claude Code | `CLAUDE.md` | 每次会话开始即读；`/memory` 可快速编辑 |
| Codex | `AGENTS.md` | 原生约定 |
| Cursor | `AGENTS.md` | 原生支持；记忆集中在这里，别拆进 `.cursor/rules` |
| GitHub Copilot | `AGENTS.md` | 原生支持；若已有 `.github/copilot-instructions.md` 也会被读取 |
| Hermes | `AGENTS.md` | 原生；git 根目录到工作目录链式加载；也可装成 hub 技能 |
| OpenHands | `AGENTS.md` | 原生——它的系统提示词要求 agent 维护这个文件 |
| Gemini CLI | `GEMINI.md` | 主文件；也可以在 `GEMINI.md` 里写一行指向 `AGENTS.md` |
| 其他工具 | `AGENTS.md` | 跨工具通用约定；查你的工具文档 |

每个工具的坑与 30 秒自检法：[templates/integrations/](templates/integrations/)。

## 工作原理（四句话）

1. 开放工作由入口文件让 AI 先读 `MEMORY.md` + `NOW.md`；明确、单点、只读的事实或记录可改为定位后只读所属一节，最多两次读取。无命中、冲突、问题扩大或要动手时退出快车道；高风险工作叠加相关权限与红线，不自动全量读取。
2. `INDEX.md` 把「帮我找 X」从搜索变成查找，新文件在创建那一刻就被登记。
3. 每周健康检查在混乱累积前抓到漂移——杂物、残余、未登记的文档。
4. 每周对账抓另一种漂移：日志声称的与状态文件显示的之间的差距。

一切都是纯 Markdown，你可以读、`git diff`、直接改。没有向量库、没有服务、没有锁定。

## 跑这套系统要花多少钱

开放工作时，`MEMORY.md` 和 `NOW.md` 组成稳定前缀，可吃提示词缓存；只需要一条明确事实时，单点快车道不加载这段固定前缀。下面的算例仍按开放工作的固定前缀计算。

按 Kimi K3 在 2026-11-05 的 Moonshot 刊例价算笔账。健康的 `MEMORY.md` 在健康检查强制执行的约 8k 估算 token 软上限以内，整个前缀按 10k token 计；每天 100 次调用，一个月过表的前缀量是 30M token：不走缓存是 $90.00（每百万输入 token $3.00），缓存命中是 $9.00（每百万 $0.30）。前缀没动就便宜重读；真改了记忆，按全价输入计一次。

## 已在用？升级

把 [PROMPT.zh-CN.md](PROMPT.zh-CN.md) 里的 **L2 —— 升级检查** 提示词粘给你的 AI。它会识别你的版本（靠首行标记注释或文件指纹），给出增量升级清单——你逐项批准。**你的内容永远不会被覆盖。** 每个版本都发 GitHub Release（含迁移说明），watch 这个仓库即可收到通知。版本历史与迁移步骤：[CHANGELOG.md](CHANGELOG.md)；从早期版本迁移的一页卡：[upgrade/pre-1.0.md](upgrade/pre-1.0.md)。

## 路线图

至今已交付：收工仪式、深度健康检查（十项扫描：漂移、预算、老化、密钥卫生、提交沉默）、对账审计、信任培养模式、工具接入、代码版本模块、中文版、文件式记忆治理，以及带事件日志和编号计数器的受检写入通道。开源部分管的是一台机器上的一个项目：经命令行的每次写入都记下是哪个 agent 写的，编号不会撞。团队之间、跨机器的多 agent 记忆纪律属于商业层，架构评审与托管值守也在其中，见 [COMMERCIAL.md](COMMERCIAL.md)。自 1.0.0 起用语义化版本号；早期迭代（v1–v4.1）已并入 1.0.0——见 [CHANGELOG.md](CHANGELOG.md)。

## 这个仓库里还有

- [`templates/`](templates/)——NOW / INDEX / LOG 模板、可选 MAP / CAPABILITIES / FAILURES / PROFILE 模板，以及健康检查与对账脚本，可直接复制。
- [`templates/integrations/`](templates/integrations/)——每工具一张卡：入口文件、坑、30 秒自检。
- [`extras/memory-governance/`](extras/memory-governance/)——通过一个零依赖 CLI 提供传导、前提检查、矛盾历史、验收回执、改动路由、登记审计、地图同步、记忆分裂与领域分裂、受检写入、事件日志与编号计数器。
- [`extras/memory-cli/`](extras/memory-cli/)——`uvx wallaby-memory` 和 `npx wallaby-memory` 背后的一条命令安装：记忆文件、治理 CLI、Memory MCP 服务器和项目级客户端配置一步到位，带握手自检和 `restore` 撤回。
- [`extras/memory-mcp/`](extras/memory-mcp/)——把同一套记忆文件做成 MCP 服务器：读取、查找、提议、记日志、查能力表、为改动出路由卡；写入先脱敏，提议不进 MEMORY.md。
- [`examples/growing-project/`](examples/growing-project/)——两个 agent 共用一个项目的记忆一个月。命令行把其中一个 agent 一直在内部改动的目录提名出来，`apply --confirm` 把它升格成领域；之后下一个要改它的 agent 调 `memory_read`，会拿到领域文档和近况。离线，一条命令。
- [`extras/benchmarks/longmemeval/`](extras/benchmarks/longmemeval/)——用 Memory MCP 的两个读取工具复跑 LongMemEval-S：落题、用你自己的 API key 作答、按官方提示词判分，报一遍跑完和含错题重答两个分数。
- [`skills/agent-memory-rules/`](skills/agent-memory-rules/)——整套系统打包成可安装的 agent 技能（SKILL.md + 两个检查脚本），适配 Hermes 及任何认 SKILL.md 约定的工具。
- [`extras/skill-forge/`](extras/skill-forge/)——Skill Forge：技能本身的生命周期治理。需求推导、按实测规格生成、故障台账、优化回路——MCP 服务器、提示词包、SKILL.md 技能三种形态。
- [`upgrade/`](upgrade/)——版本间的一页升级卡。
- [`COMMERCIAL.md`](COMMERCIAL.md)——商用授权：什么免费、什么要授权、怎么联系。
- [`templates/v1/`](templates/v1/)——v1 起始模板：带 token 预算的 `AGENTS.md` 和三层结构的 `MEMORY.md`。仍然能用；`init` 建的是现在的结构。
- [`examples/`](examples/)——填好的 MEMORY / NOW / INDEX 示例，另有 10 个脱敏合成失败条目。

## 谁在做

Wallaby Token（WALLABY DATA PTY LTD，ABN 90 701 729 964）提供精选大模型推理云服务。这套记忆系统每天跑在我们自己的项目上——不是我们卖的说辞，是我们依赖的基础设施。用它不需要 Wallaby 账号。关于我们：[wallabytoken.com](https://www.wallabytoken.com)。

## 许可证

[Apache License 2.0](LICENSE)。可以使用、修改、分发，用在商业产品里也可以；把副本交给别人时带上 [NOTICE](NOTICE) 文件。许可证不包括 Wallaby 的名称和标志。需要支持，或者想要不在这个仓库里的那部分，见 [COMMERCIAL.md](COMMERCIAL.md)。

1.5.2 及更早的版本保持发布时的许可证：v4.0.1 起是 MIT 加 Commons Clause，更早是纯 MIT。
