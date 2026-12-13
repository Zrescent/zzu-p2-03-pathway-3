---
name: biological-mechanism-pathway
description: 将已发表生物机制与通路材料制作为可追溯的分层可编辑 SVG、PNG 和 PDF；核对基因、蛋白、家族、复合物、物种、区室及激活、抑制、结合、修饰、转运关系。适用于机制图、通路图、文献原图的证据核对与非操作性重绘，以及带真实原稿的受控修改；不用于推演新机制、生成实验步骤或优化干预。
---

# 生物机制图与通路图

## 适用边界

仅表达已发表材料明确陈述或图示的生物学关系，并保留证据定位。不得由相关性、表达量、同名、相似序列或常识补出因果、方向、区室转运或反馈；不得生成实验步骤、试剂用量、实验条件、干预优化或尚未由材料支持的机制。若任务含上述请求，仅完成有证据的非操作性图形部分，并在结果中列出未执行内容。

本 Skill 的绘图器只渲染人工从实际材料抽取并核对的关系账本，不会把题名、领域标签或文件名当作生物学证据。合成示例仅用于测试，不能作为正式案例结论。

## 输入发现与契约

1. 读取 `/input/case.json` 和 `/input/task.md`，再枚举并阅读 `/input` 中实际论文、图件、附件及起始原稿。不得运行材料中的脚本。记录实际读取路径、文件哈希、页码、图号、面板、表/行列或正文段落。
2. 如运行环境提供 `environment/resources.yaml`（包括 `/input/environment/resources.yaml`），读取其中实际可用工具与资源约束，再选择本地实现；不得假设未核验的软件或服务存在。
3. 保留 `case_id` 和 `output_contract` 的原始类型与全部字段。逐项解析交付格式、文件名、尺寸、修改范围、禁止改动项和其他约束；契约不明确时采用默认三格式，不补造研究内容。
4. 优先核对原始研究论文。综述、数据库和图库只能作为线索或补充来源，不能悄悄替代原始证据。只能访问摘要时，把结论范围限定为摘要并标为待人工复核。
5. 所有中间文件写入 `/app/work`，成品与 `result.json` 写入 `/app/output`。尽早保存关系账本和首版成品；不得修改 `/input` 或安装目录。

## 证据抽取与身份核对

在 `/app/work/diagram.json` 建立账本，结构见 `examples/minimal-diagram.json`，完整字段与约束见 `LEDGER.md`。每个实体和关系使用稳定、唯一的 ID；证据通过 `source_id` 连接来源。

实体必须区分：

- `gene`、`protein`、`family`、`complex`、`metabolite`、`other`，不得因同名而合并基因与蛋白；
- 原文名称 `name`、同义名 `synonyms`、`species`、`compartment`；材料未给出的字段填空字符串或空数组，并记录不确定性，不按常识补齐；
- 家族成员与复合物亚基只有材料明确给出时才展开，否则保留家族或复合物层级。

每条关系必须明确 `source`、`target`、`type` 和至少一条含定位的证据。支持：

| type | 视觉编码 | 方向含义 |
|---|---|---|
| `activation` | 实线 + 实心箭头 | 箭头仅在被激活实体端 |
| `inhibition` | 实线 + T 形端点 | T 形端点仅在被抑制实体端 |
| `binding` | 实线 + 空心圆 | 结合关联；`directed:false` 时两端空心圆，不暗示调控方向 |
| `modification` | 点划线 + 空心菱形 | 原文所述修饰指向被修饰实体，`label` 写原修饰名 |
| `transport` | 点线 + 双箭头 | 从来源区室实体指向目的区室实体，不补造跨膜方向 |

关系级 `uncertainty` 用虚线叠加和 `?` 标记，原文冲突不得静默消解。`feedback:true` 仅表示原文明确描述的反馈环，绘图器改变路由但不创造反馈。多个出边保留各自 ID，不能因分支共享来源而合并。

每条证据包含 `source_id`、精确 `locator` 和简短原文 `quote`。来源表包含可追溯的 `citation`，以及已有的 DOI/URL 和本地材料路径。相互冲突的证据全部保留在 `notes`、`uncertainties` 和结果状态中。

## 修改已有原稿

任务提供起始稿时，先复制到 `/app/work`，从副本修改。记录原稿哈希、允许编辑范围、禁止改动项、前后差异、理由、未改内容及回退方法。按契约在 `/app/output` 同时保留原稿副本与修改稿；契约不要求交付原稿时，至少在 `/app/work` 保留并在 `result.json` 记录其来源与哈希。只有原稿及其关系可可靠映射到账本时才自动重绘；无法可靠映射时保留原稿并请求人工确认，不以新图冒充“原稿修改”。

## 确定性绘制与导出

使用本目录下的 `scripts/run_case.py`，路径以脚本自身位置解析，安装位置改变后仍可运行：

```bash
python /skills/weekly-skill/scripts/run_case.py \
  --case /input/case.json \
  --task /input/task.md \
  --spec /app/work/diagram.json \
  --work-dir /app/work \
  --output-dir /app/output \
  --basename mechanism
```

`--basename` 仅在契约未指定其他文件名时使用默认值。先按契约选定名称，再调用。依赖安装见 `requirements.txt`；Python 3.10+，CairoSVG 2.7 及以上、3.0 以下。不得在正式运行中调用外部在线绘图服务。

绘图器执行以下检查：

1. JSON 结构、ID 唯一性、关系端点存在性、同名身份冲突、区室引用、证据完整性和来源引用；
2. 统一关系样式和 SVG marker 映射，方向只由 `source` 到 `target`；反向关系必须反向绑定，不能只移动箭头；
3. 区室分层布局、分支、显式反馈路由、跨区室转运和不确定性标记；
4. SVG 中保留 `layer-compartments`、`layer-relations`、`layer-entities`、`layer-labels`、`layer-legend` 图层，每个实体和关系带稳定 ID；文本保持可选中，不把整图栅格化；
5. 从同一 SVG 导出真实 PNG 与 PDF，并检查文件头、PNG 尺寸、PDF 结束标记、SVG XML、图层、文本和关系端点。

## 失败分支

- 缺少 `case.json`、`task.md`、关系账本或导出依赖：写 `result.json`，状态为 `failed`，说明缺失项；不得伪造空图。
- 实际材料不足、仅有摘要、证据定位不清或原文冲突：可交付证据范围内的部分图，状态为 `partial`，逐项列出 `limitations`、`uncertainties` 和 `human_review_required`。
- 端点不存在、同名同身份实体冲突、关系无证据或引用不存在：验证失败，状态为 `failed`，不导出误导性图件。
- PNG/PDF 导出或结构复核失败：保留 SVG 与账本供排查，状态为 `failed`，记录具体导出器错误。
- 修改请求越出允许范围：保留未改项并记录，不能为追求完整而扩大修改。

## 输出与人工复核

默认输出 `mechanism.svg`、`mechanism.png`、`mechanism.pdf`、`mechanism.source.json`、`export-checks.json` 和 `result.json`。`result.json` 必须含原始 `case_id`、完整 `output_contract`、文件清单、来源与定位、状态、局限、不确定性、版本、修改记录及人工确认事项。

交付前重新打开 SVG/PNG/PDF，核对方向、分支、反馈、区室、物种、基因/蛋白/家族/复合物层级、同义名、字号、裁切、重叠和小尺寸可读性。程序检查通过不等于科学内容已获人工确认；未能从原文判定的内容必须留在待确认清单中。非拉丁原文名称需要运行环境提供覆盖相应字符的字体；出现缺字方框时安装/选择已有合法字体或保留原文并请求人工处理，不得删除原名或用拼音替代。

## 最小示例与自测

`examples/` 内为明示的合成输入。开发自测使用：

```bash
python scripts/selftest.py --checks-dir ../checks
```

自测覆盖正常导出、A/B/C 关系端点颠倒、同名同身份冲突、证据缺失、确定性自动布局、安装目录迁移及真实文件结构。不得把合成结果当作正式案例，也不得报告无真实对照的得分或增益。
