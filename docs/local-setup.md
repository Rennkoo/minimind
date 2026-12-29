# 本地安装与验证指南

## 环境要求

- Python 3.10 或更高版本
- CPU 可运行最小演示；正式训练建议使用 NVIDIA GPU
- Windows 用户建议使用 PowerShell 或 WSL2

## Windows 一键安装

在仓库根目录执行：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup_windows.ps1
```

默认安装 CPU 版 PyTorch。如果已安装 NVIDIA 驱动并希望使用 CUDA 12.4：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup_windows.ps1 -Gpu
```

安装完成后验证：

```powershell
.\.venv\Scripts\python.exe -c "import torch; print(torch.__version__); print('CUDA:', torch.cuda.is_available())"
```

## 运行最小闭环

该命令使用仓库中的小型演示数据，验证数据读取、预训练、SFT、权重保存和重新加载流程：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\run_demo.ps1
```

输出权重会写入 `out/`，断点会写入 `checkpoints/`。这些目录已被 Git 忽略。

## 使用官方数据训练

先按照 [数据集说明](../dataset/dataset.md) 下载数据，再执行：

```powershell
cd trainer
..\.venv\Scripts\python.exe train_pretrain.py --data_path ..\dataset\pretrain_t2t_mini.jsonl --save_weight pretrain
..\.venv\Scripts\python.exe train_full_sft.py --data_path ..\dataset\sft_t2t_mini.jsonl --from_weight pretrain --save_weight full_sft
cd ..
.\.venv\Scripts\python.exe eval_llm.py --weight full_sft
```

Linux 或 WSL2 将 `.venv\Scripts\python.exe` 替换为 `.venv/bin/python`，并使用正斜杠路径。

## GitHub 提交边界

应该提交源代码、配置、文档和 `*_demo.jsonl`。不应提交 `.venv/`、`out/`、`checkpoints/`、`*.pth` 或官方大数据集。提交前检查：

```powershell
git status --short --ignored
git diff --check
```

## 训练前检查数据集交叉重复

使用 Python 标准库即可检查。第一个文件为待检集，--against 后面为训练集。可用以下命令故意让两个路径相同，确认能识别重复。

```bash
python scripts/check_samples.py sft dataset/sft_demo.jsonl --against dataset/sft_demo.jsonl
```

仓库自带两条对话。这个反例预期报告 2 条 split_overlap 并返回 1。实际使用时替换第一个文件为验证集。纯文本用 pretrain 模式。

- 规范化 Unicode 和空白后逐条精确匹配。对话会比较完整的角色与内容序列。同问题、不同答案不会触发该规则。
- line 是待检集行号，reference_line 指向训练集中首次出现的位置。交叉重复优先于文件内重复，同一行只计一次。
- 退出码 0 表示通过，1 表示待检集有问题，2 表示参数、读取或参考集错误。脚本不会自动删除样本，无法判断语义近似或改写泄漏。默认使用内存索引，大文件可切换到临时磁盘索引。

## 大样本去重

```bash
python scripts/check_samples.py pretrain dataset/pretrain_demo.jsonl --disk-index
python scripts/bench_samples.py
```

第一条命令也可与 `--against` 同用。SQLite 临时库按数据集分别记录规范化样本的 SHA-256 摘要及首次行号，连接关闭时清理。需要可写的临时目录。摘要相等视为重复，未逐字节二次比对。该模式会增加磁盘访问与运行时间，单行特别大时仍需足够内存。

第二条命令在 Linux 或 WSL2 生成 10 万行合成文本，每条包含编号和 512 个 B。两次检查分别在独立进程运行，预期得到 95,000 个唯一有效样本和 5,000 条重复。脚本会核对完整 JSON 报告，输出两组耗时和峰值常驻内存。数据生成不计入耗时，绝对数值与文件系统、机器和 Python 版本有关。

## 浏览器预检查

下载 [review_samples.html](../scripts/review_samples.html) 后在浏览器打开。将 JSONL 拖入，选择「仅预训练文本」或「仅对话 SFT」，按 Ctrl / ⌘ + Enter。点击问题可选中对应行。展开「对照训练集」粘贴或载入另一份 JSONL，可查看跨文件的首个匹配行。自动识别适合探索混合示例。

每份文件限制 1 MiB、10,000 行。导出报告不含正文，「保存正文」另存当前输入。页面不会持久化编辑。浏览器版用于小样本初查，仅支持简单对话。正式核验使用命令行指定同一种格式，较大数据可加 `--disk-index`。
