# Hidumper 三种抓取方式对比说明

本目录包含通过 `scripts/compare_hidumper_methods.py` 对 `docs/image_size_misuse.md` 中提到的三种 ArkUI 组件树抓取方案做的真实测试产物：

1. **方法一：主机重定向（`hdc … > file`）**  
   - 获取 Focus Window：`hdc shell hidumper -s WindowManagerService -a -a` → 解析 `Focus window: <id>`。  
   - 直接在主机端把输出重定向到本地文件：  
     ```bash
     hdc shell hidumper -s WindowManagerService -a "-w <window_id> -default" > method1.txt
     ```  
   - 该方式完全由主机 shell 接管重定向，不再依赖 `/data/local/tmp` 权限。（`docs/image_size_misuse.md` 中提到的“重定向到 /data/local/tmp”属于同一思路的早期做法，若设备允许读取该路径也可以按文档方法验证。）
2. **方法二：直接读取 stdout**  
   - 获取 Focus Window：同方法一。  
   - 直接运行：  
     ```bash
     hdc shell hidumper -s WindowManagerService -a "-w <window_id> -default" > method2.txt
     ```  
   - 文件 `method2.txt` 即为 ArkUI 组件树。
3. **方法三：官方 `--zip` + `hdc file recv`**  
   - 获取 Focus Window：同上。  
   - 生成 zip：  
     ```bash
     hdc shell hidumper -s WindowManagerService -a "-w <window_id> -default" --zip
     ```  
     命令输出中会包含 `The result is:/data/log/hidumper/<ts>.zip`。  
   - 拉取：`hdc file recv /data/log/hidumper/<ts>.zip ./method3.zip`  
   - 解压：`unzip method3.zip`，读取其中 `log.txt` 作为组件树文本。  
   - 结合 `phone_agent/hdc/hidumper.py` 的做法，还会在 `/data/local/tmp/autoglm_hidumper/...` 写引用标记，方便排查。

## 计时方式

- 脚本内部针对每个方法使用 `time.perf_counter()` 记录壁钟时间：在真正执行命令前打点，直到完整流程结束（包括设备写文件、`hdc file recv`、解压/落盘）后再取差值。
- 方法一的时长=重定向命令 + 拉取文件。
- 方法二的时长=hidumper stdout 完整返回的时间。
- 方法三的时长=执行 `--zip` + 轮询 zip 文件存在 + `hdc file recv` + 解压 `log.txt` 的总耗时。

## 实验环境

- 设备：`192.168.31.204:5555`
- App：`cn.damai.hongmeng`（`EntryAbility`）
- 每种方法重复 5 次
- 命令：`PYTHONPATH=. scripts/compare_hidumper_methods.py --device-id 192.168.31.204:5555 --bundle cn.damai.hongmeng --ability EntryAbility --iterations 5`
- 输出目录：`analysis/hidumper_compare_20260108_213822/`

## 结果摘要

### 批次：`analysis/hidumper_compare_20260108_222839/`（App：`cn.damai.hongmeng`）

- 报表：`analysis/hidumper_compare_20260108_222839/report.md:1-34`。
- **方法一（主机重定向）**：5/5 成功，平均耗时 **13.13 s**，输出 5.08 MB / 4.06 万行。
- **方法二（stdout）**：5/5 成功，平均耗时 **13.04 s**，输出体积相同。
- **方法三（`--zip`）**：5/5 成功，平均耗时 **1.53 s**，输出内容与方法二一致。

### 批次：`analysis/hidumper_compare_20260108_223135/`（App：`com.sankuai.hmeituan`）

- 报表：`analysis/hidumper_compare_20260108_223135/report.md:1-34`。
- **方法一（主机重定向）**：5/5 成功，平均耗时 **8.73 s**，输出 3.34 MB / 2.51 万行。
- **方法二（stdout）**：5/5 成功，平均耗时 **8.71 s**，输出体积相同。
- **方法三（`--zip`）**：5/5 成功，平均耗时 **1.41 s**，输出体积一致且最快。

所有原始数据（逐次 dump、zip）、结构化统计 (`data/results.json`) 与文字总结 (`report.md`) 均在对应目录，可按需查看。

## 手动测试 
```
hdc shell "hidumper -s WindowManagerService -a '-a'"
```
0.368 total

```
time hdc shell "hidumper -s WindowManagerService -a '-w 1100 -default'" > a1.txt
```
9.762 total

```
time hdc shell "hidumper -s WindowManagerService -a '-w 1100 -default'"
```
8.925 total

