# 初柒 CHU QI｜拼豆 Skill 与实体制作流程对照

2026-12-15。检索了中英文公开网页、代码仓库、开源 Skill、工具操作指南和厂商项目说明。以下为实际打开的代表性来源。研究记录供开发与排查按需读取。

| 公开来源 | 看到了什么 | 对初柒的实际改动 |
|---|---|---|
| [CIawevy 拼豆 Skill](https://github.com/CIawevy/pindou-skill/blob/main/SKILL.md) | 文字与图像入口、参数记录、用户看图、网格提取、色板映射与输出材料清单。 | 保留已经确定的插画原图确认顺序。在实际格数或用色冲突时，用同一原图做可比候选，并按原图保护白豆和关键局部。 |
| [Make Pindou Pattern Skill](https://github.com/Syfyivan/make-pindou-pattern/blob/main/SKILL.md) | 关注不同输入类型的识别特征，先看原稿，再看小尺寸细节与挂件连接。 | 用实际矩阵找斜接分块、孤立豆和单格连接点，回到画面确认，不自动增删格。 |
| [kuizuo 拼豆工作台](https://github.com/kuizuo/pin-dou) 与 [拼豆搭子使用说明](https://www.pindoudazi.com/support/faq/) | 同一工程内可对用色、尺寸、图案预览和材料量做精修。 | 用少量无编号候选对照关键细节，导出前仍用本包确认的矩阵和材料量。 |
| [pypindou](https://github.com/HansBug/pypindou) | 提供可用色约束、低色数设置和小区域清理策略。 | 沿用本地允许色号入口。对杂点以原图证据和实际局部排查，有意义的单豆高光、文字端点继续保留。 |
| [PinDou 分板导出](https://github.com/better12138/PinDou) 与 [AiPindou 图纸说明](https://github.com/JackXhl/ai-pindou) | 工具将图纸按板编号分页，提供分区用量或打印校准提示。 | 增加按实板划分的 PNG、可选 A4 参考 PDF 和逐板材料表，色号位置可与全图对上。 |
| [i拼豆工作台指南](https://ipindou.vip/guide) 与 [Perler 多板官方项目](https://perler.com/content/project_guides/perler-project-guide_pelicans.pdf) | 分区摆豆、材料和板的布局，以及实际尺寸图的具体用途。 | 增加拼板总览和全图坐标，区分按编号读图与按实际格距贴板。 |
| [Perler 拼接板说明](https://perler.com/products/large-square-pegboards-2-ct) 与 [Artkal 豆规格说明](https://www.artkalfusebeads.com/blogs/faq/artkal-beads-size) | 具体板具可拼接，材料规格依产品而定。 | 按用户实际钉板分区。不沿用别家板数或色卡，也不统一推断豆径等于格中心距。 |

本轮独立实现程序和测试。外部项目的代码、色卡和作者图纸未装入发布包。没有使用用户测试图做设计。来源功能按可读文档记录，未运行第三方服务或进行实体打样。现有 MARD 221 数据和 H1 状态继续使用本包记录。
