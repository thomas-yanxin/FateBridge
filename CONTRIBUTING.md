# 贡献指南

欢迎一起改进 FateBridge，让术数、占星与心理测量计算更易接入、结果依据更易核对。算法、接口、测试和文档都欢迎贡献。

贡献可以从一个可复现的问题或具体使用需求开始，整理为可审查的改动和 Pull Request。环境配置和技术约束见[开发指南](docs/developer/development-guide.md)，首次安装与验证见[快速入门](docs/developer/getting-started.md)。

阅读导航：[开始贡献](#开始贡献) · [报告问题](#报告问题) · [修改约束](#修改约束) · [验证](#提交前验证) · [提交 PR](#提交与-pull-request) · [同步 Fork](#保持-fork-同步)

贡献的典型闭环为：**安装（`uv sync --extra dev`）→ 复现（最小虚构请求 + `doctor`）→ 修改 → 验证（领域测试与静态检查）→ 贡献（提交与 PR）**。

## 开始贡献

先检查已有 [Issues](https://github.com/thomas-yanxin/FateBridge/issues) 和 [Pull Requests](https://github.com/thomas-yanxin/FateBridge/pulls)，避免重复工作。范围较大的新能力或接口变更先在 Issue 中说明用例、输入输出与兼容策略。文档修正可直接准备 PR；页面分工与写作要求见[文档写作与单一信源](docs/developer/development-guide.md#文档写作与单一信源)。

外部贡献者 Fork 后创建分支；已有仓库写权限者可在自己的工作分支开发：

```bash
git clone https://github.com/YOUR_USERNAME/FateBridge.git
cd FateBridge
git remote add upstream https://github.com/thomas-yanxin/FateBridge.git
git fetch upstream
git switch -c feat/your-change upstream/master
uv sync --extra dev
uv run --extra dev fatebridge doctor
```

包管理统一使用 uv；依赖变更使用 `uv add`／`uv remove` 更新 `pyproject.toml`。开发工具依赖使用 `uv add --optional dev <package>`。PR 目标分支为 `master`。仓库使用 `src` 布局，后续命令通过 `uv run --extra dev` 运行，以确保使用刚安装的包和开发工具；环境安装详情见[快速入门](docs/developer/getting-started.md)。

## 报告问题

一个可复现的报告能更快区分环境问题、输入校验和算法偏差。请附上：

- 实际版本或提交、操作系统、Python 与相关依赖版本；可运行 `uv run --extra dev fatebridge doctor` 收集环境诊断。
- 最小请求或完整 CLI 命令，以及预期结果和实际结果。
- 涉及时间或精度时，注明时区、坐标、太阳时策略、分析日期及返回的星历模型。
- 若有独立参考，给出其版本、来源与比较口径。

用虚构资料或脱敏后的请求复现，不附姓名、真实生日、API 密钥或包含个人数据的完整请求／响应载荷。安全问题请按 [SECURITY.md](SECURITY.md) 私下报告。

## 修改约束

持久工程约束统一维护在 [AGENTS.md 工程契约](AGENTS.md#2-开发与维护-fatebridge仓库工程契约)；工具定义、请求模型、共享计算和 REST／MCP／CLI 的同步要求见[开发指南](docs/developer/development-guide.md)。文档分工见[文档写作与单一信源](docs/developer/development-guide.md#文档写作与单一信源)。

算法修复提供有依据的边界／回归用例，保留独立参考的来源、期望值和门槛；不能从生产输出重新冻结答案来替代正确性验证。修改前检查工作区，保留无关改动。

## 提交前验证

按[开发指南的验证与质量门禁](docs/developer/development-guide.md#4-验证与质量门禁)选择与改动相关的领域、合同和静态检查。自包含云端检查可在本地运行：

```bash
uv run --extra dev python scripts/run_ci_checks.py
```

它只执行脚本明列的集合；完整本地回归还需要对应外部数据。共享计算或合同改动须核对 REST、MCP 与 CLI，具体命令与 CI 范围统一维护在开发指南。

纯文档变更运行 `uv run --extra dev python scripts/check_docs.py` 与[文档验证命令](docs/developer/development-guide.md#文档验证命令)；修改生成源后重新生成并检查派生文件。报告实际测试结果与跳过项，不将本地通过写成 CI 已通过。

版本与数据打包变更还需检查 `pyproject.toml`、版本常量、CHANGELOG 和 wheel 的数据文件；发布流程见 [构建与发布](docs/developer/development-guide.md#构建与发布)。

## 提交与 Pull Request

先检查工作区，再只暂存本次改动：

```bash
git status --short
git diff
git add <本次修改的文件>
git commit -m "docs: clarify integration contracts"
git push -u origin feat/your-change
```

保持一个 PR 聚焦一个问题，让审查者能够从描述直接找到变更和验证。提交信息使用 `feat`、`fix`、`docs`、`refactor`、`perf`、`test` 或 `chore` 等类型，可加范围。PR 描述说明具体问题、修改后行为、相关 Issue 以及实际测试结果。

审查反馈处理后，继续推送同一分支。不要在共享工作分支上为同步上游而重置或覆盖他人的改动。

## 保持 Fork 同步

工作区干净时更新本地 `master`；若已产生本地提交且无法快进，先审查差异再决定如何合并：

```bash
git fetch upstream
git switch master
git merge --ff-only upstream/master
git push origin master
```

回到工作分支后，根据团队约定合并或 rebase。
