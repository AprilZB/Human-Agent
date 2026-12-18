---
doc_uid: KB-EQUIP-001
title: 非 IoT 设备早班人工点检与保养台账规范
category: EQUIPMENT_MAINT
category_label: 设备运维知识
owner_user_id: SHARED
owner_user_name: 工厂共享知识
tags: [非IoT设备, 人工点检, 预防性保养, 台账规范]
status: ACTIVE
updated_at: 2026-11-25 10:54:19
---
# 非 IoT 设备早班人工点检与保养台账规范

## 1. 适用设备清单
涵盖电子称重台、激光喷码机、视觉检测仪、工业扫码枪、自动贴标机、中包热封机（EQ-ZB 系列）、灭菌传输窗（EQ-TB 系列）及自动装盒机。

## 2. 班前人工点检要求
1. 每日 **08:00 开班前** 完成本班组所辖设备点检，通过「人工数据维护 → 设备点检/保养」录入点检状态。
2. 若发现异响、温控漂移、机械卡滞，须立即登记为 **REPAIRING（维修中）**，严禁带病开机生产。
3. 临近保养周期（status = `MAINT_DUE`，如 EQ-TB-02、EQ-WS-02）的设备，须在当班结束前完成人工保养确认并更新台账。
