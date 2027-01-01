# 批量加班提交接口文档

## 概述

本文档描述了批量加班提交相关接口，包含1个获取访问令牌的接口和1个批量加班提交接口。

---

## 1. 获取访问令牌 (AccessToken)

### 接口地址
```
GET /api/common/accesstoken
```

### 请求参数
| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| appId | string | 是 | 应用程序ID，由Gaia分发给不同开发者的开发者ID |
| secret | string | 是 | 秘钥，由Gaia分发给不同开发者 |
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
1. accessToken有效期为30分钟（从调用时生成时间计算，非返回时间）
2. 考虑性能，不用每次请求接口都调用获取accessToken的接口，建议每隔25分钟获取一次
3. 在请求需要验证accessToken的接口时，统一将参数放置在请求的头文件中，参数名为 `accessToken`

---

## 2. 批量加班提交接口

### 接口概述

| 属性 | 说明 |
|------|------|
| **接口名称** | 批量加班提交 |
| **接口路径** | `POST /api/Microport/overtime/submit` |
| **功能描述** | 批量提交多人多天的加班申请，系统按员工分组，每人生成一个独立的审批流程 |
| **流程代码** | `SPROCESSBATCHOVERTIMEFORM` |

---

## 请求说明

### 请求头

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| accessToken | string | 是 | 访问令牌，通过 token 接口获取 |
| Content-Type | string | 是 | `application/json` |

### 请求体

请求体为加班记录数组 `List<OverTimeRequest>`：

```json
[
    {
        "EmpId": "10001",
        "OTDate": "2024-01-15",
        "OTActualDate": "2024-01-15",
        "StartTime": "18:00",
        "EndTime": "21:00",
        "Remark": "项目上线加班"
    },
    {
        "EmpId": "10001",
        "OTDate": "2024-01-16",
        "OTActualDate": "2024-01-16",
        "StartTime": "18:00",
        "EndTime": "20:00",
        "Remark": "项目上线加班"
    },
    {
        "EmpId": "10002",
        "OTDate": "2024-01-15",
        "OTActualDate": "2024-01-15",
        "StartTime": "19:00",
        "EndTime": "22:00",
        "Remark": "紧急需求处理"
    }
]
```

### 请求参数说明

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| EmpId | string | 是 | 员工工号 |
| OTDate | string | 是 | 加班日期（排班日期），格式：`yyyy-MM-dd` |
| OTActualDate | string | 是 | 实际加班日期，格式：`yyyy-MM-dd`。通常与 OTDate 相同；当加班跨日时，填写加班开始时间所在的日期 |
| StartTime | string | 是 | 加班开始时间，格式：`HH:mm` |
| EndTime | string | 是 | 加班结束时间，格式：`HH:mm` |
| Remark | string | 否 | 加班说明 |

---

## 响应说明

### 成功响应

```json
{
    "result": true,
    "data": {
        "TotalCount": 2,
        "SuccessCount": 2,
        "FailCount": 0,
        "Details": [
            {
                "EmpId": "10001",
                "Status": "success",
                "FormNo": "OT2024011500001",
                "FormTitle": "张三 2024-01-15~2024-01-16 多人批量加班申请单",
                "TotalHours": "5.00",
                "DateRange": "2024-01-15~2024-01-16",
                "RecordCount": 2,
                "ErrorMessage": null
            },
            {
                "EmpId": "10002",
                "Status": "success",
                "FormNo": "OT2024011500002",
                "FormTitle": "李四 2024-01-15 多人批量加班申请单",
                "TotalHours": "3.00",
                "DateRange": "2024-01-15",
                "RecordCount": 1,
                "ErrorMessage": null
            }
        ]
    }
}
```

### 部分失败响应

```json
{
    "result": true,
    "data": {
        "TotalCount": 2,
        "SuccessCount": 1,
        "FailCount": 1,
        "Details": [
            {
                "EmpId": "10001",
                "Status": "success",
                "FormNo": "OT2024011500001",
                "FormTitle": "张三 2024-01-15 多人批量加班申请单",
                "TotalHours": "3.00",
                "DateRange": "2024-01-15",
                "RecordCount": 1,
                "ErrorMessage": null
            },
            {
                "EmpId": "10002",
                "Status": "fail",
                "FormNo": null,
                "FormTitle": null,
                "TotalHours": null,
                "DateRange": null,
                "RecordCount": 1,
                "ErrorMessage": "员工不存在"
            }
        ]
    }
}
```

### 失败响应

```json
{
    "result": false,
    "errorCode": "E001",
    "errorMsg": "入参为空"
}
```

### 响应参数说明

**成功时 (result=true)：**

| 参数名 | 类型 | 说明 |
|--------|------|------|
| result | bool | 请求是否成功，true-成功 |
| data | object | 返回数据 |

**失败时 (result=false)：**

| 参数名 | 类型 | 说明 |
|--------|------|------|
| result | bool | 请求是否成功，false-失败 |
| errorCode | string | 错误码 |
| errorMsg | string | 错误信息 |

**data 对象：**

| 参数名 | 类型 | 说明 |
|--------|------|------|
| TotalCount | int | 按员工分组后的总人数 |
| SuccessCount | int | 提交成功的员工数 |
| FailCount | int | 提交失败的员工数 |
| Details | array | 每个员工的处理结果明细 |

**Details 明细字段：**

| 参数名 | 类型 | 说明 |
|--------|------|------|
| EmpId | string | 工号 |
| Status | string | 状态：`success`-成功，`fail`-失败 |
| FormNo | string | 表单编号（成功时返回） |
| FormTitle | string | 表单标题（成功时返回） |
| TotalHours | string | 总加班时数（成功时返回） |
| DateRange | string | 日期范围（成功时返回） |
| RecordCount | int | 该员工的加班记录条数 |
| ErrorMessage | string | 错误信息（失败时返回） |

### 错误码说明

| 错误码 | 说明 |
|--------|------|
| 0001 | Token 验证失败 |
| E001 | 入参为空 |
| E002 | 存在工号为空的记录 |

---

---

## 注意事项

1. **一人一流程**：同一工号的多条加班记录会合并成一个审批流程
2. **部分成功**：批量提交时，每个员工独立处理，部分失败不影响其他员工
3. **原子性**：单个员工的所有加班记录要么全部成功，要么全部失败
4. **时数累加**：同一人同一考勤周期内的加班时数会累加校验
