# 考勤明细查询接口文档

## 概述

本文档描述考勤明细查询相关接口，包含 1 个获取访问令牌的接口和 1 个考勤明细查询接口。

考勤明细查询接口按"人员 + 日期"返回每个人每天的班次，以及当天的请假、出差/外出、加班单据（包含审批中和审批完成的单据）。

---

## 1. 获取访问令牌 (AccessToken)

### 接口地址
```
GET /api/common/accesstoken
```

### 请求参数
| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| appId | string | 是 | 应用程序ID，由 Gaia 分发给不同开发者的开发者ID |
| secret | string | 是 | 秘钥，由 Gaia 分发给不同开发者 |
| companyCode | string | 是 | 公司代码 |

### 请求示例
```
GET http://your-domain/api/common/accesstoken?appId=your-app-id&secret=your-secret&companyCode=your-company-code
```

### 响应示例

#### 成功响应
```json
{
  "result": true,
  "data": {
    "accessToken": "c285efcf5667bc4c689c3a4126b32e271525229787"
  }
}
```

#### 失败响应
```json
{
  "result": false,
  "errorCode": "S_00001",
  "errorMsg": "开发者ID或秘钥不正确"
}
```

### 备注
1. accessToken 有效期为 30 分钟（从生成时间开始计算，非返回时间）
2. 考虑性能，不必每次请求接口都获取 accessToken，建议每隔 25 分钟获取一次
3. 请求需要验证 accessToken 的接口时，统一将该参数放在请求头中，参数名为 `accessToken`

---

## 2. 考勤明细查询接口

### 接口概述

| 属性 | 说明 |
|------|------|
| **接口名称** | 考勤明细查询 |
| **接口路径** | `POST /api/Microport/GetAttendanceDetail` |
| **功能描述** | 按组织（含子组织）或工号，查询指定日期范围内每个人每天的班次、请假、出差/外出、加班信息 |

---

## 请求说明

### 请求头

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| accessToken | string | 是 | 访问令牌，通过 token 接口获取 |
| Content-Type | string | 是 | `application/json` |

### 请求体

```json
{
    "unitCode": "D1001",
    "empId": "",
    "startDate": "2026-12-14",
    "endDate": "2026-12-16",
    "pageIndex": 1,
    "pageSize": 500
}
```

### 请求参数说明

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| unitCode | string | 与 empId 至少填一个 | 组织编码。传入后返回该组织及其所有子组织下的人员 |
| empId | string | 与 unitCode 至少填一个 | 工号。两者都填时，返回满足两个条件的人员 |
| startDate | string | 是 | 开始日期，格式：`yyyy-MM-dd` |
| endDate | string | 是 | 结束日期，格式：`yyyy-MM-dd`，不能早于开始日期。开始日期和结束日期的跨度最多 31 天（含首尾两天） |
| pageIndex | int | 否 | 页码，从 1 开始，默认 1 |
| pageSize | int | 否 | 每页条数，以人天（人员 × 天）为维度分页，默认 500，最大 1000 |

> 说明：分页按"人员 × 天"计算。例如 10 个人查询 3 天，共 30 条，`pageSize` 为 20 时，第 1 页返回 20 条，第 2 页返回 10 条。

---

## 响应说明

### 成功响应

```json
{
    "result": true,
    "pageCount": 1,
    "pageIndex": 1,
    "pageSize": 500,
    "data": [
        {
            "orgName": "研发中心/软件部",
            "employeeNo": "A001001",
            "employeeName": "张三",
            "date": "2026-12-14",
            "shiftName": "标准白班(08:30-17:30)",
            "leaves": [],
            "trips": [],
            "overtimes": []
        },
        {
            "orgName": "研发中心/软件部",
            "employeeNo": "A001001",
            "employeeName": "张三",
            "date": "2026-12-15",
            "shiftName": "标准白班(08:30-17:30)",
            "leaves": [
                {
                    "type": "事假",
                    "duration": "4",
                    "unit": "小时",
                    "status": "审批中"
                },
                {
                    "type": "年假",
                    "duration": "4",
                    "unit": "小时",
                    "status": "完成"
                }
            ],
            "trips": [],
            "overtimes": [
                {
                    "type": "平时加班",
                    "startTime": "2026-12-15 19:00",
                    "endTime": "2026-12-15 21:00",
                    "unit": "小时",
                    "status": "完成"
                }
            ]
        },
        {
            "orgName": "研发中心/软件部",
            "employeeNo": "A001001",
            "employeeName": "张三",
            "date": "2026-12-16",
            "shiftName": "标准白班(08:30-17:30)",
            "leaves": [],
            "trips": [
                {
                    "type": "出差",
                    "duration": "1",
                    "unit": "天",
                    "status": "完成"
                }
            ],
            "overtimes": []
        }
    ]
}
```

### 无数据响应

查询条件下没有符合的人员或日期时，`data` 返回空数组：

```json
{
    "result": true,
    "pageCount": 0,
    "pageIndex": 1,
    "pageSize": 500,
    "data": []
}
```

### 失败响应

```json
{
    "result": false,
    "errorCode": "E007",
    "errorMsg": "组织编码和工号至少填写一个"
}
```

### 响应参数说明

**外层：**

| 参数名 | 类型 | 说明 |
|--------|------|------|
| result | bool | 请求是否成功，true-成功，false-失败 |
| pageCount | int | 总页数 |
| pageIndex | int | 当前页码 |
| pageSize | int | 每页条数 |
| data | array | 考勤明细，每个元素对应某个人某一天 |
| errorCode | string | 错误码（仅失败时返回） |
| errorMsg | string | 错误信息（仅失败时返回） |

**data 元素（某人某天）：**

| 参数名 | 类型 | 说明 |
|--------|------|------|
| orgName | string | 组织名称 |
| employeeNo | string | 工号 |
| employeeName | string | 姓名 |
| date | string | 日期，格式：`yyyy-MM-dd` |
| shiftName | string | 班次名称 |
| leaves | array | 当天的请假单列表，没有请假时为空数组 |
| trips | array | 当天的出差/外出单列表，没有出差/外出时为空数组 |
| overtimes | array | 当天的加班单列表，没有加班时为空数组 |

**leaves、trips 元素：**

| 参数名 | 类型 | 说明 |
|--------|------|------|
| type | string | 类型名称，例如：事假、年假、出差 |
| duration | string | 时长 |
| unit | string | 时长单位：`天` 或 `小时` |
| status | string | 单据状态：`审批中` 或 `完成` |

**overtimes 元素：**

| 参数名 | 类型 | 说明 |
|--------|------|------|
| type | string | 加班类型名称，例如：平时加班、节日加班 |
| startTime | string | 加班开始时间，格式：`yyyy-MM-dd HH:mm` |
| endTime | string | 加班结束时间，格式：`yyyy-MM-dd HH:mm`。跨天加班时为次日日期 |
| unit | string | 单位，固定为 `小时` |
| status | string | 单据状态：`审批中` 或 `完成` |

### 错误码说明

| 错误码 | 说明 |
|--------|------|
| 0001 | Token 验证失败 |
| 0002 | 系统异常，请联系管理员 |
| E001 | 入参为空 |
| E002 | 开始日期或结束日期格式不正确，应为 `yyyy-MM-dd` |
| E003 | 结束日期不能早于开始日期 |
| E004 | 查询时间跨度不能超过 31 天 |
| E005 | 每页条数超过上限，最大 1000 |
| E006 | 组织编码不存在 |
| E007 | 组织编码和工号至少填写一个 |
| E008 | 开始日期和结束日期不能为空 |

---

## 注意事项

1. **返回范围**：只返回有排班记录的日期。没有排班记录的日期不会出现在结果中。
2. **单据状态**：请假、出差/外出、加班只返回"审批中"和"完成"两种状态的单据，已驳回、已终止的单据不返回。
3. **同一天多张单据**：同一天有多张同类单据时，都会在对应数组中返回（例如一天请了两次假，一张审批中、一张已完成，`leaves` 中有两个元素）。
4. **组织范围**：传入 `unitCode` 时，返回该组织及其全部下级组织的人员。
5. **时间跨度**：为控制数据量，单次查询的日期跨度（含首尾两天）最多 31 天，需要更长时间范围时请分多次查询。
