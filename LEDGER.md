# 证据账本字段说明

账本只记录人工从实际材料核对后的内容。绘图器不会从文献自动推断实体或关系，也不会把示例中的 A/B/C 替换成猜测的生物名称。

## 顶层字段

| 字段 | 类型 | 要求 |
|---|---|---|
| `schema_version` | string | 固定为 `1.0` |
| `title` | string | 图题；不使用题名补造机制 |
| `synthetic` | boolean | 合成自测设为 `true`；正式材料通常省略或为 `false` |
| `sources` | array | 至少一个来源 |
| `compartments` | array | 已报告区室；空字符串表示未报告，不猜测 |
| `entities` | array | 至少一个实体，ID 唯一 |
| `relations` | array | 至少一条关系，ID 唯一 |
| `canvas` | object | 可选 `width`、`height`、`png_scale`；PNG 倍率 1–4，默认 2 |
| `notes` | string array | 与全图有关的说明 |
| `uncertainties` | string array | 保留原文不确定性或冲突 |
| `limitations` | string array | 缺材料、仅摘要、无法判定等；非空时结果为 `partial` |
| `human_review_required` | string array | 必须人工确认的事项 |
| `changes` | object array | 初始抽取和后续修改的前后差异、理由、未改项、回退方法 |

ID 使用 ASCII 字母开头，后续可含字母、数字、`.`、`_`、`:`、`-`，最长 128 字符。推荐使用 `A-protein`、`A-gene` 一类稳定且能区分身份的 ID；ID 不是证据，仍需核对名称、类型、物种和区室。

## `sources[]`

```json
{
  "id": "src-primary-1",
  "citation": "完整文献题录或附件名称",
  "kind": "primary",
  "doi": "材料明确给出的 DOI",
  "url": "材料明确给出的公开链接",
  "local_path": "paper.pdf"
}
```

- `kind` 为 `primary`、`review`、`database` 或 `other`。正式任务没有任何 `primary` 时会产生警告，应说明证据范围。
- `local_path` 可省略；存在时相对于账本目录或 `/input` 解析。文件必须真实可读，运行器记录 SHA-256；路径缺失会失败。哈希只证明文件身份，不证明抽取正确。
- 不为未知 DOI、URL、卷期页码补值。只能读摘要时，在 `limitations` 写明，并把 locator 定位到摘要。

## `compartments[]`

```json
{"id": "cytosol", "label": "Cytosol", "x": 60, "y": 150, "width": 870, "height": 400}
```

`label` 使用原文区室名。`x/y/width/height` 是一组可选画布坐标，单位 px；若提供应四个一起提供。省略时使用确定性纵向区室布局。未报告区室的实体进入 `Compartment not reported`，不代表新的生物学定位。

## `entities[]`

```json
{
  "id": "A-protein",
  "name": "A",
  "kind": "protein",
  "synonyms": ["原文同义名"],
  "species": "原文物种",
  "compartment": "cytosol",
  "x": 260,
  "y": 320,
  "evidence": [
    {"source_id": "src-primary-1", "locator": "p. 4, Fig. 2A", "quote": "简短原文证据"}
  ]
}
```

- `kind`：`gene`、`protein`、`family`、`complex`、`metabolite`、`other`。
- `name` 保留原名；`synonyms` 保留材料明确给出的同义名。未知 `species` 或 `compartment` 用空字符串。
- `x` 与 `y` 是可选节点中心坐标，必须成对出现。密集图建议按原稿或契约提供明确坐标和 `route`，并目检边交叉；省略时采用每个区室内的确定性网格。
- 同名、同类型、同物种、同区室的两个 ID 会触发 `duplicate_entity_identity`。同名但类型、物种或区室不同的人为核对身份后可共存，产生 `shared_display_name` 警告，不会自动合并。
- 每个实体至少一条证据。证据定位可以是页码、图号/面板、表/行列、正文段落或数据行列；`quote` 是支持该身份或区室的简短原文，不是解释性改写。

## `relations[]`

```json
{
  "id": "r-act-1",
  "source": "A-protein",
  "target": "B-family",
  "type": "activation",
  "directed": true,
  "label": "",
  "feedback": false,
  "uncertainty": "",
  "route": [{"x": 400, "y": 180}],
  "curve": 0,
  "evidence": [
    {"source_id": "src-primary-1", "locator": "p. 5, Fig. 3B", "quote": "简短原文证据"}
  ]
}
```

- `type`：`activation`、`inhibition`、`binding`、`modification`、`transport`。五类使用不同线型或端点，并在图例中采用同一映射。
- 除 `binding` 可设 `directed:false` 外，其余关系必须有方向。`source`/`target` 同时决定数据绑定、路径起终点和 marker，不允许仅翻转箭头图形。
- `binding` 默认无调控方向，两端空心圆；材料明确需要有向关联展示时可设 `directed:true`，仍不解释为激活或抑制。
- `modification` 的 `label` 必填，写原文修饰名。`transport` 两端必须是不同已报告区室；未报告区室会要求人工复核。
- `feedback:true` 只能来自材料明确反馈描述。它选择曲线路由，不会检查或创造新的反馈机制。
- `uncertainty` 非空时增加点线叠加与 `?`，并进入结果的待确认清单。
- `route` 是可选中间点数组，坐标为节点中心同一画布坐标系；`curve` 是可选二次曲线偏移。同时提供时优先 `route`。自动并行边/反向边会分离路由，但仍需人工目检。
- 每条关系至少一条证据。共同来源、共同靶点、分支或反馈不能作为省略证据的理由。

## 结果状态

- `success`：账本、导出和结构复核通过；仍可能包含已经明示的原文不确定性。
- `partial`：在证据范围内交付，但 `limitations` 或显式人工确认项非空。
- `failed`：输入、证据、端点、同名身份、导出或结构检查失败；不会把无证据或冲突账本包装成成功图件。

`result.json` 保留 `case_id` 和原始 `output_contract` 全部字段。`mechanism.source.json` 是输入账本的逐字副本；`export-checks.json` 记录图层、文本、实体、方向、重叠、裁切、PNG 和 PDF 检查。科学内容仍需对照原材料复核，程序通过不等于文献结论已获认证。
