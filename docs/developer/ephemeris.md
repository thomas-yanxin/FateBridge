# 星历数据安装与运行模型

[文档中心](../README.md) · [快速入门](getting-started.md) · [运行配置](configuration.md) · [故障排除](troubleshooting.md)

本页为 FateBridge 外部星历配置、路径解析与太阳交节模型的单一信源。准备外部星历前请先完成[安装](getting-started.md#安装)。常规安装与普通计算不会自动下载外部星历；除 `--verify-only` 外，以下获取命令均需要网络连接。

## 模型选择与降级边界

`swisseph` Python 库可导入只说明原生库存在，不代表外部 `.se1` 数据文件已配置。缺少 `.se1` 时，核心星盘会回退至内置 Moshier 模型或离线近似轨道，而显式非整宫宫制与西占推运（`astro/timing*`、事件与生命周期技法）缺乏可用运行时时会直接返回 `dependency_missing`。

每次星历相关调用后，发生降级时默认响应会直接提示 `run_metadata.engine_is_approximate=true`，需要核对详细后端模型（`chart_profile.ephemeris_model`：`swieph`、`jpl`、`moshier`、`mixed`）时请附带 `include=["audit"]`；安装或切换目录后须重启对应进程（REST / MCP）。

## 默认数据目录与自定义路径

所有外部星历数据均支持通过 `FATEBRIDGE_HOME` 统一指定根目录（支持 `~` 展开，展开后须为绝对路径）；未设置 `FATEBRIDGE_HOME` 时，默认写入并自动发现 `~/.fatebridge/` 下对应子目录。若仅需为单个模型指定位置，也可通过各下载/构建命令的 `--dest` / `--output` 或单模型环境变量单独覆盖。

| 数据类别 | 默认目录（未设置 `FATEBRIDGE_HOME`） | 全局覆盖变量 | 单模型显式覆盖 |
| --- | --- | --- | --- |
| Swiss `.se1` 分段 | `~/.fatebridge/ephe/` | `FATEBRIDGE_HOME` | `--dest` + `SE_EPHE_PATH` |
| 严格 JPL DE441 内核 | `~/.fatebridge/jpl-de441/` | `FATEBRIDGE_HOME` | `--dest` + `SE_EPHE_PATH`（仍需 `FATEBRIDGE_JPL_FILE`） |
| DE441 连续行星系数分片 | `~/.fatebridge/de441/` | `FATEBRIDGE_HOME` | `FATEBRIDGE_DE441_DIR` |
| VSOP2013 太阳库 | `~/.fatebridge/vsop2013/` | `FATEBRIDGE_HOME` | `--output` + `FATEBRIDGE_VSOP2013_MANIFEST` |
| AA1996 太阳库 | `~/.fatebridge/aa1996/` | `FATEBRIDGE_HOME` | `--output` + `FATEBRIDGE_AA1996_MANIFEST` |

运行时解析顺序：若设置了非空 `SE_EPHE_PATH`，Swiss 与严格 JPL 目录均优先使用 `SE_EPHE_PATH`；未设置 `SE_EPHE_PATH` 时依次检查 `$FATEBRIDGE_HOME/jpl-de441/`（仅当设置了 `FATEBRIDGE_JPL_FILE` 且文件存在）、`$FATEBRIDGE_HOME/ephe/`（含完整已校验文件组），最后在未设置 `FATEBRIDGE_HOME` 时回退仓库根目录 `<repo>/ephe/`。

## 安装 Swiss `.se1` 分段文件

### 默认目录与年份范围下载

未传 `--dest` 时，`fetch_ephe` 默认下载到 `$FATEBRIDGE_HOME/ephe/`（未设置 `FATEBRIDGE_HOME` 时为 `~/.fatebridge/ephe/`），下次运行 FateBridge 会自动发现已校验文件，无需导出 `SE_EPHE_PATH`：

```bash
uv run --extra dev python -m fatebridge.fetch_ephe
uv run --extra dev python -m fatebridge.fetch_ephe --years 9999
uv run --extra dev python -m fatebridge.fetch_ephe --year-range 1 9999 --verify-only
```

`--years` 与 `--year-range` 与 `--files` 互斥；`--verify-only` 可离线校验本地已有文件，还可通过 `--base-url` 指定镜像或 `--manifest` 指定自定义清单。

### 自定义目录与 `SE_EPHE_PATH` 限制

需要统一改到其他目录时，设置 `FATEBRIDGE_HOME=/absolute/path/to/fatebridge-data` 后直接运行下载命令（无需额外配置 `SE_EPHE_PATH`）；若仅将文件放入任意自定义目录，用 `--dest` 指定可写目录并导出 `SE_EPHE_PATH`：

```bash
uv run --no-project --with fatebridge python -m fatebridge.fetch_ephe --dest /absolute/path/to/ephe
export SE_EPHE_PATH=/absolute/path/to/ephe
```

Windows PowerShell 使用 `$env:SE_EPHE_PATH="C:\path\to\ephe"`。非空 `SE_EPHE_PATH` 在 Swiss 底层优先于代码传入的默认路径；多目录在 Unix 下用 `:` 或 `;` 分隔，Windows 保留盘符冒号。**整条 `SE_EPHE_PATH` 字符串须控制在 242 个编码字节以内（单个文件拼接路径须小于 256 字节）**，超长会导致底层静默回退。

## 严格 JPL DE441

跨年代高精度核对可安装完整原始 DE441 二进制内核；省略 `--dest` 时默认写入 `$FATEBRIDGE_HOME/jpl-de441/`（未设置时为 `~/.fatebridge/jpl-de441/`），未设置 `SE_EPHE_PATH` 时运行时会自动发现该目录，只需设置短文件名 `FATEBRIDGE_JPL_FILE`：

```bash
uv run --extra dev python -m fatebridge.fetch_jpl
uv run --extra dev python -m fatebridge.fetch_jpl --verify-only
export FATEBRIDGE_JPL_FILE=linux_m13000p17000.441
```

如需下载到其他目录，传入 `--dest /absolute/path/to/jpl-de441` 并同时导出 `SE_EPHE_PATH=/absolute/path/to/jpl-de441` 与 `FATEBRIDGE_JPL_FILE=linux_m13000p17000.441`。因 Swiss 2.10.03 限制完整文件路径不超过 255 字节，建议将下载目录控制在 232 字节以内。企业代理或自签名证书环境可传 `--ca-file /absolute/path/to/ca.pem`。配置后重启服务，可通过 `include=["audit"]` 在结果中核对实际模型与 `physical_ephemeris_source.files`。

## DE441 系数分片与太阳交节模型

### `FATEBRIDGE_DE441_DIR` 系数分片

Git 仓库与 Python 分发包（wheel / sdist）均不包含约 600 MiB 的 `de441-planetary-*-part-*.bin.gz` 连续行星系数分片。默认未设置 `FATEBRIDGE_DE441_DIR` 时，引擎会先检查 `$FATEBRIDGE_HOME/de441/`（未设置 `FATEBRIDGE_HOME` 时为 `~/.fatebridge/de441/`）是否已放置完整分片；若不存在且缺少外部 `.se1`，`native` 太阳交节与近似行星轨道会自动采用零体积内置降级路径（`pyswisseph` 内置 Moshier / `analytic_solar` / `astronomy-engine`）。若已单独下载分片归档到其他目录，请将 `FATEBRIDGE_DE441_DIR` 设为该目录的绝对路径；显式设置了 `FATEBRIDGE_DE441_DIR` 但目录下缺少所需分片时，引擎返回不可自动重试的 `ephemeris_source_inconsistent`（`issues[].code="de441_archive_missing"`）。

### `FATEBRIDGE_SOLAR_TERM_MODEL` 太阳交节模型

太阳交节在 `FATEBRIDGE_SOLAR_TERM_MODEL=auto` 下，1700–2300 年默认采用随包分发的 DE440 共享太阳系数（若设置了 `FATEBRIDGE_JPL_FILE` 则优先走严格 DE441）。可选显式模式及对应环境变量如下：

| 模式取值 | 说明与环境变量 |
| --- | --- |
| `auto`（默认） | 1700–2300 年优先使用随包 DE440；若启用 `FATEBRIDGE_JPL_FILE` 则用严格 DE441 |
| `de440` / `native` / `swiss` / `analytic` | 分别显式锁定随包 DE440（1700–2300 年）、原生路径、Swiss 物理文件或 ERFA 解析对照 |
| `spk` | 需配合 `FATEBRIDGE_SOLAR_SPK_FILE` 指定外部 SPK 内核并安装 `jpl` 可选依赖 |
| `vsop2013` | 需先运行 `fatebridge.fetch_vsop2013`（默认写入 `~/.fatebridge/vsop2013/` 并自动发现，或用 `--output <dir>` 配合 `FATEBRIDGE_VSOP2013_MANIFEST`；1700–2300 年） |
| `aa1996` | 需先运行 `fatebridge.fetch_aa1996`（默认写入 `~/.fatebridge/aa1996/` 并自动发现，或用 `--output <dir>` 配合 `FATEBRIDGE_AA1996_MANIFEST`） |

严禁将显式 `analytic`、`spk`、`de440`、`aa1996`、`vsop2013` 与严格 `FATEBRIDGE_JPL_FILE` 混用，或在计算过程中替换外部文件，否则引擎返回 `ephemeris_source_inconsistent`（503，`retryable=false`）。如需校验或重建随包系数档案，运行 `uv run --extra dev python scripts/astronomy/build_coefficient_archives.py --check`；外部数据与三方许可见 [NOTICE](../../NOTICE)。
