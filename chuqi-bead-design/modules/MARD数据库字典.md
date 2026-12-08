# MARD 221色数据库字段字典

## 色号清单
A26、B32、C29、D26、E24、F25、G21、H23、M15，总计221。

## 字段
- code：MARD色号
- family：色系
- source_hex：附件DOCX底色值
- source_rgb：附件底色RGB
- source_lab：由附件数字RGB换算的D65参考Lab
- source_status：附件数字底色/缺失/待核验
- physical_rgb/hex/lab：实物校准字段
- physical_batch：实物批次
- photo_id：校准照片编号
- validation_level：S/A/B/C
- purchase_status：可采购/待确认/停产/未知
- inventory_qty：库存数量
- douhaopin_status：待测试/通过/失败
- last_verified：最后核验日期

## 重要状态
当前已知：从用户DOCX提取220条单元格数字底色，H1无独立填充。所有附件数字底色都不是实物校准值。
