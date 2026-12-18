# 初柒 CHU QI｜拼豆全流程 Skill

账号117148516｜当前版本 V6.6｜仓库按用户要求公开。

## 当前使用

- [V6.6 主入口](chuqi-bead-design/SKILL.md)
- [完整 V6.6 ZIP](初柒_CHUQI_拼豆全流程Skill_V6.6_完整封装.zip)
- [安装与调用](chuqi-bead-design/安装与调用说明.md)
- [原创设计调研与访问范围](chuqi-bead-design/references/research-2026-12-08.md)
- [原创设计执行流程](chuqi-bead-design/references/original-design-workflow.md)
- [用户沟通方式](chuqi-bead-design/references/user-conversation.md)
- [四平台执行建议](chuqi-bead-design/references/platform-adaptation.md)
- [验证记录](chuqi-bead-design/tests/V6.6_验证记录_2026-12-18.md)

V6.6 增加真实色号原生像素画和局部整格修整方式。同一矩阵生成清晰的无编号网格像素稿、纯净母版及正式施工图。见 [原生整格像素画母版](chuqi-bead-design/references/native-pixel-art.md)。

V6.5 新增全图逐区放大对照与实际视觉复核。检查同版文件、覆盖范围和每区待修项，全部审阅后才进行正式交付。见 [逐区放大比较并修整](chuqi-bead-design/references/detail-fidelity.md#逐区放大比较并修整)。

V6.4 先在原规格内处理极细描边、五官线和色点，按实际源像素中心走势保留线条，报告细节抢格并重新校验。见 [极细线投影](chuqi-bead-design/references/source-supported-production.md#极细线按真实走势落格)。

V6.3 原创原图展示前，按实际锁定格数试转和看图自检。关键细节丢失或黏连时先优化原图，规格确需调整时提出具体选择。见 [原创适配自检](chuqi-bead-design/references/original-printability.md)。

V6.2 用户确认聊天原图后可直接继续像素制图，保存高清原图作为可选的精确取色方式。文件数据不可得但画面清楚时，采用可见原图的视觉转绘流程和真实色号像素母版，按实际范围核对。见 [直接制图方法](chuqi-bead-design/references/attachment-intake.md#原文件不可下载时直接做)。

V6.1 原创在画原图前锁定钉板格数、图案宽×高和豆规格。像素与施工沿用确认的尺寸。见 [原创规格锁定](chuqi-bead-design/references/locked-original-series.md#先锁定钉板和整图格数)。

V6.0 从无编号稿定位碎色，比较修色前后的相邻跳色，并可按实体钉板导出单色照拼图。同步补充备料、摆豆、对接缝和试熨。见 [制作与分板](chuqi-bead-design/references/build-preparation.md) 和 [软件与实物做法调研](chuqi-bead-design/references/research-2026-12-17-software.md)。

V5.9 增加细密原图的像素稿审阅。多数实体格出现低源色覆盖时，先停在无编号候选，经实际看图和用户确认后再施工或分板。[细密图转换与审阅](chuqi-bead-design/references/source-supported-production.md#细密图转换与审阅)

V5.8 检查原创插画的平涂和描边。转格时按原图归并相近颜色，保护真实细节，并拦截统一色区内的错误色号。[平涂与描边统一用色](chuqi-bead-design/references/source-supported-production.md#平涂与描边统一用色)

V5.7 支持 [聊天附件直接识图与制图](chuqi-bead-design/references/attachment-intake.md)。本地或连接调用可使用当前聊天图片；有原始附件数据时，转换与核对直接读取，无需用户另存图片。

V5.6 要求有图任务先 [逐张查看附件](chuqi-bead-design/prompts/01_用户图片分析与保护_重建版.md)，按每张图的用途与用户指定的保留、修改、禁改要求出图。实际成稿逐项核对，偏离先修再展示。

V5.5 补充 [制作规格、连接检查与分板](chuqi-bead-design/references/build-preparation.md)。无底板挂件可定位孤立豆与单格连接，大图按实板出总览、每板坐标和用量、施工 PNG 与可选 A4 PDF。原图确认后的实际格数和用色按需要对比。公开来源和对照结果见 [研究记录](chuqi-bead-design/references/research-2026-12-15-construction.md)。

V5.4 增加 [网图查重和成品审阅](chuqi-bead-design/references/design-quality-and-web-review.md)。第三方图片做新款先检索再独立设计。纯文字可直接构思或按需查阅通用办法。原图和像素稿分别核对实际观感、原创结构和细节，达标后交付。

V5.3 在启动时先询问用户想做什么。选方向、确认原图、看像素稿和领取施工图时都给简短的下一步指引。见 [沟通示例](chuqi-bead-design/references/user-conversation.md)。

V5.2 先展示完整插画原图，等用户确认后才制作像素稿和同色板合图。像素稿按原图核对后再出施工图。多款只推进已确认原图的款式。见 [出图流程](chuqi-bead-design/references/locked-original-series.md)。

V5.1 规定测试图片只用于排查和复测。每次原创从当次需求出发，按用户本次明确指定的用途使用对应参考图或系列资料。

V5.0 增加按锁定像素母版逐格出施工图的程序。核对施工图编号和底色，支持同色板分件及透明合图。

V4.9增加 [源色依据与统一生产入口](chuqi-bead-design/references/source-supported-production.md)：修复实际测试中的坐标硬改格和缺源图重画问题；源色面积投票、背景策略、细线源色投影及逐格施工候选读回均有实际程序支持。78项程序回归通过，实际三款104×104候选已复测32,448格；104格仍有细线/曲线近似限制，不承诺完全无损或零错误。

V4.8保留的 [原图与母版锁定](chuqi-bead-design/references/locked-master-workflow.md) 和限定范围交付门禁，逐格核对JSON/CSV/PNG与人工细节凭据；加入 [原创与已有角色分流](chuqi-bead-design/references/original-generation-routing.md)，修正Kitty主题被标独立原创的问题。方法与实际访问边界见 [本轮调研](chuqi-bead-design/references/research-2026-12-13.md)。本版不承诺任意尺寸无损、机器保证所有细节或平台解除拦截。

V4.7保留的 [五官与关键细节保真](chuqi-bead-design/references/detail-fidelity.md)：先看无编号预览与原图局部，眉眼嘴/道具丢失时逐格修补，不合格不交。矩阵程序改为默认等比居中，并支持绑定基础指纹的人工逐格修补；不会自动识别或证明五官恢复。32项程序回归通过，未做四平台效果实测。

V4.6保留的日常制作反复抓取网页的风险：默认用本地方法和附件，资料按阶段加载；本次明确要求搜索、看链接或专项核对时才联网。选定方向后先生成原图，完整档案在定稿时整理。没有做性能计时，不承诺固定速度。

V4.5保留的多作者方法学习与参考转译：阅读12位或组创作者的代表性公开资料，按本题用途选方法，排除来源的具体表达，再复核自己的实际图。范围与边界见 [本轮研究](chuqi-bead-design/references/research-2026-12-09.md)，执行见 [参考转译方法](chuqi-bead-design/references/multi-creator-learning.md)。未声称看完全部作品或认证原创。

继承V4.4精简用户询问：只问影响下一步的问题，给直观选项与推荐，沿用已知信息，不倾倒专业设定或完整参数表。继承V4.3的不同结构方案、设计档案和本地重复风险检查；确认实际原图后才制图。

逐格色号、原图交付、初柒品牌展示、豆好拼纯净导入规则及 MARD 221 原始资料继续保留。H1仍待核对。未实测的平台出图与豆好拼导入不写成通过；本包不提供全网无同款或版权认证。

新任务以 V6.6 主入口为准。新版上传并核验后替换上一版 ZIP，并更新下载链接。历史版本通过 Git 提交记录追溯。

初柒 CHU QI｜账号117148516｜未经授权禁止转载、搬运及商用。
