# 最小合成调用示例

这是抽象 A/B/C 的合成测试，不是已发表生物机制。运行后应得到：

- `mechanism.svg`：五个命名图层、三个实体、三条关系，文本可选中；
- `mechanism.png`：PNG 文件头正确，尺寸为 SVG 画布的 2 倍；
- `mechanism.pdf`：PDF 文件头和 EOF 完整；
- `mechanism.source.json`：逐字保留下列合成账本；
- `export-checks.json`：方向、图层、文件格式和尺寸检查；
- `result.json`：保留 `case_id` 与完整 `output_contract`，标出合成状态、来源和不确定性。

在本示例目录执行（将路径替换为实际安装位置）：

```bash
python /skills/weekly-skill/scripts/run_case.py \
  --case minimal-case.json \
  --task minimal-task.md \
  --spec minimal-diagram.json \
  --work-dir ./work \
  --output-dir ./output \
  --basename mechanism
```

依赖安装：`python -m pip install -r ../requirements.txt`。
