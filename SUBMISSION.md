# 参赛说明：biological_mechanism_pathway

## 好任务

本题要求的不只是通路图美观，而是把已发表材料中的生物身份、关系方向和证据定位忠实映射为可编辑图形。常见失误包括把同名基因与蛋白合并、把家族或复合物不当展开、颠倒激活/抑制端点、把结合画成激活、忽略物种和区室、用自动布局补出反馈，以及用“PNG/PDF 已生成”代替科学复核。

本 Skill 将任务限定为已发表材料的非操作性表达与证据核对。运行时必须读取 `case.json`、`task.md` 和实际材料，优先原始论文；每条实体和关系都要有来源、定位和简短原文。缺材料、仅摘要、原文冲突与无法判定分别进入局限、不确定性或待确认项，不推演新机制、实验步骤或干预优化。

该任务具有明确的工程验收对象：证据账本、五类关系映射、分层可编辑 SVG、真实 PNG/PDF、原始账本副本、变更记录、导出检查和完整 `result.json`。抽象 A/B/C 自测可以独立验证端点颠倒和同名冲突，不依赖正式案例答案。

## 好作品

交付包由以下部分构成：

- `SKILL.md`：输入发现、文献核对、身份与关系规则、修改原稿、执行顺序、失败分支、输出和人工复核；
- `LEDGER.md`：自定义证据账本的完整字段、坐标、来源、不确定性和状态约定；不宣称替代 SBGN-ML；
- `scripts/pathway.py`：结构与语义校验、确定性布局、五类线型/端点、SVG 图层、CairoSVG 本地导出和文件结构复核；
- `scripts/run_case.py`：独立读取案例、任务和账本，核验本地材料哈希，保存原始账本，保留 `case_id` 与原始 `output_contract` 全字段，并输出状态、来源、局限、变更和文件哈希；
- `scripts/selftest.py`：从迁移后的 `weekly-skill` 副本执行合成验收，并审计包文件；
- `examples/`：可运行的最小合成案例与预期输出；
- `requirements.txt`：Python 3.10+，CairoSVG 2.7 及以上、3.0 以下；本次实测为 Python 3.12.14、CairoSVG 2.9.1。

图形使用 `layer-compartments`、`layer-relations`、`layer-entities`、`layer-labels`、`layer-legend` 五个图层。实体和关系带稳定 ID，SVG 文本保持可选择，PNG 与 PDF 从同一 SVG 派生。激活、抑制、结合、修饰、转运分别采用实心箭头、T 形端点、空心圆、点划线菱形和点线双箭头；关系颜色不是唯一编码。无向结合两端均为空心圆，避免暗示调控方向。不确定性保留点线叠加与 `?`。

开发前核验了 PathVisio、libsbgnpy、LibSBGN 和 SyBLaRS 的 README、LICENSE、依赖及关键实现，固定 commit 和采用决定见包外 `checks/github-references.md`。仅借鉴统一线端注册、结构与语义校验分离、preset 布局、同源多格式导出和文件签名检查；未复制第三方源码、schema、样式或测试图，未运行未核验脚本，也不依赖在线绘图服务。

## 好效果

本地合成验收已覆盖五条路径：

1. **正常路径**：4 个实体实际覆盖基因、蛋白、家族和复合物，5 条关系覆盖激活、抑制、结合、修饰和转运，同时含分支、显式反馈、跨区室和不确定性；SVG 五图层、28 个文本元素、无嵌入栅格图、无节点重叠或越界；PNG 为真实 3000 × 2060 像素，PDF 文件头与 EOF 完整。
2. **端点变更**：仅将 `r-act` 从 A-protein → B-family 改为 B-family → A-protein，并同步修改合成证据；SVG 数据绑定、路径终点和目标箭头均联动，原始终点 `(541.44, 315.0)` 变为 `(368.56, 255.0)`，未在来源端增加箭头。
3. **同名同身份冲突**：两个 ID 对应同名、同类型、同物种、同区室实体时返回 `duplicate_entity_identity`，状态 `failed`，保留账本，不导出图件。正常路径中的 A 基因与 A 蛋白则保持为不同身份。
4. **证据缺失**：空 `evidence` 返回 `missing_evidence`，状态 `failed`，不生成无证据关系图。
5. **自动布局**：移除全部实体坐标和区室框后仍成功导出，节点重叠和越界列表均为空。

所有运行均从 `checks/runs/installed/weekly-skill/` 的迁移副本执行，资源定位不依赖开发目录。最小示例另在 `checks/minimal-example/output/` 完整跑通。正常 PDF 经 Poppler `pdfinfo` 确认为 1 页，`pdftotext` 可提取图题、实体、关系标签和图例，`pdftoppm` 重渲染后完成目检。开发中修复了 CairoSVG 对竖直描边 T 形 marker 的边界框错误、过大 marker、缺字体通用中文标注及关系标签描边对比度问题。

当前证据仅证明合成案例的功能和文件质量，没有正式赛题材料或真实对照，因此不报告科学正确率、得分、提速或增益数值。密集真实通路仍需人工安排坐标和路由；非拉丁名称需要可用字体；SVG 已核对图层与可选文本，但未在 Inkscape/Illustrator 中进行人工编辑验收。详细执行记录和限制见 `checks/validation.md` 与 `checks/selftest-summary.json`。
