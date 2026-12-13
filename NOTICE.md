# 独立实现与第三方方法来源

本题绘图与校验脚本为独立实现，没有复制第三方源码、schema、样式表、测试图或答案。

开发前核验了 PathVisio/pathvisio（Apache-2.0）、matthiaskoenig/libsbgnpy（MIT）、sbgn/libsbgn（LGPL-2.1+ 或 Apache-2.0）和 iVis-at-Bilkent/syblars（MIT）。仅借鉴统一线端注册、结构与语义校验分层、preset 布局、同一矢量场景多格式导出及真实文件签名检查等通用方法。固定 commit、核验位置和采用决定记录在本题 `checks/github-references.md`，该记录不是运行时依赖。

本包不宣称生成 SBGN-ML。运行输入是带证据定位的自定义 JSON 账本，科学内容由使用者从实际已发表材料抽取并核对。
