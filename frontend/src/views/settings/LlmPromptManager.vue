<template>
  <div class="prompt-manager-wrap">
    <!-- 顶部标题栏 -->
    <div class="pm-section-header">
      <div class="pm-title-left">
        <span class="pm-cyber-title">大模型提示词全景清单与多次运行迭代调优中心</span>
        <el-tag size="small" type="info" effect="plain" class="ml-8">
          共 {{ prompts.length }} 个生产推理场景 · 支持运行日志采集 / 坏例打标 / 沙箱回放 / 多版本回滚
        </el-tag>
      </div>
      <div>
        <el-button size="small" type="primary" plain :loading="loadingPrompts" @click="refreshAll">
          刷新提示词与运行统计
        </el-button>
      </div>
    </div>

    <!-- 1. 四大场景提示词全景卡片矩阵 -->
    <el-row :gutter="14" class="mb-16" v-loading="loadingPrompts">
      <el-col :span="6" v-for="item in prompts" :key="item.prompt_code">
        <div
          class="prompt-overview-card"
          :class="{ active: selectedCode === item.prompt_code }"
          @click="selectPrompt(item.prompt_code)"
        >
          <div class="poc-top">
            <span class="poc-module">{{ item.scene_module }}</span>
            <div class="poc-badges">
              <el-tag size="small" :type="item.output_format === 'JSON' ? 'warning' : 'primary'" effect="dark">
                {{ item.output_format }}
              </el-tag>
              <el-tag size="small" :type="item.is_customized ? 'success' : 'info'">
                v{{ item.current_version }} {{ item.is_customized ? '已调优' : '默认' }}
              </el-tag>
            </div>
          </div>
          <div class="poc-name">{{ item.prompt_name }}</div>
          <div class="poc-code">编码: {{ item.prompt_code }}</div>

          <div class="poc-metrics">
            <div class="poc-metric-box">
              <div class="pm-lbl">累计运行</div>
              <div class="pm-val text-cyan">{{ item.stats?.total_runs || 0 }} <small>次</small></div>
            </div>
            <div class="poc-metric-box">
              <div class="pm-lbl">解析通过率</div>
              <div
                class="pm-val"
                :class="
                  item.stats?.success_rate == null
                    ? ''
                    : item.stats.success_rate >= 90
                      ? 'text-green'
                      : 'text-amber'
                "
              >
                {{ item.stats?.success_rate != null ? `${item.stats.success_rate}%` : '-' }}
              </div>
            </div>
            <div class="poc-metric-box">
              <div class="pm-lbl">平均耗时</div>
              <div class="pm-val">
                {{ item.stats?.avg_latency_ms != null ? `${item.stats.avg_latency_ms}ms` : '-' }}
              </div>
            </div>
            <div class="poc-metric-box">
              <div class="pm-lbl">待优化样本</div>
              <div class="pm-val" :class="(item.stats?.needs_opt_count || 0) > 0 ? 'text-danger' : 'text-muted'">
                {{ item.stats?.needs_opt_count || 0 }} <small>条</small>
              </div>
            </div>
          </div>
        </div>
      </el-col>
    </el-row>

    <!-- 2. 当前选中提示词的工作台 -->
    <el-card v-if="currentPrompt" shadow="never" class="studio-card">
      <template #header>
        <div class="studio-header">
          <div class="sh-left">
            <span class="sh-name">{{ currentPrompt.prompt_name }}</span>
            <el-tag size="small" type="primary" class="ml-8">{{ currentPrompt.scene_module }}</el-tag>
            <el-tag size="small" :type="currentPrompt.is_customized ? 'success' : 'info'" class="ml-8">
              当前生效版本: v{{ currentPrompt.current_version }}
            </el-tag>
            <span class="sh-meta ml-12">
              最近更新: {{ currentPrompt.updated_by }} {{ currentPrompt.updated_at || '' }}
            </span>
          </div>
          <el-radio-group v-model="studioTab" size="small" @change="onStudioTabChange">
            <el-radio-button value="editor">提示词详情与沙箱调优</el-radio-button>
            <el-radio-button value="runs">
              多次运行日志与复盘 ({{ currentPrompt.stats?.total_runs || 0 }})
            </el-radio-button>
            <el-radio-button value="versions">
              版本演进与回滚 (v{{ currentPrompt.current_version }})
            </el-radio-button>
          </el-radio-group>
        </div>
      </template>

      <!-- 子视图 A：提示词详情编辑 + 右侧沙箱试运行 & AI 辅助优化 -->
      <div v-show="studioTab === 'editor'">
        <div class="scene-desc-banner mb-12">
          <div><b>业务说明：</b>{{ currentPrompt.description }}</div>
          <div class="call-entry-line">
            <b>调用链路：</b><code>{{ currentPrompt.call_entry }}</code>
          </div>
        </div>

        <el-row :gutter="18">
          <!-- 左侧：提示词编辑器 -->
          <el-col :span="14">
            <div class="editor-panel">
              <div class="param-bar mb-12">
                <div class="param-item">
                  <span class="param-lbl">采样温度 (Temperature)：</span>
                  <el-input-number
                    v-model="draft.temperature"
                    :min="0"
                    :max="1.5"
                    :step="0.05"
                    :precision="2"
                    size="small"
                    style="width: 120px"
                  />
                </div>
                <div class="param-item">
                  <span class="param-lbl">最大输出 (Max Tokens)：</span>
                  <el-input-number
                    v-model="draft.max_tokens"
                    :min="20"
                    :max="4096"
                    :step="50"
                    size="small"
                    style="width: 130px"
                  />
                </div>
                <div class="param-item">
                  <span class="param-lbl">超时阈值 (秒)：</span>
                  <el-input-number
                    v-model="draft.timeout_sec"
                    :min="5"
                    :max="120"
                    :step="5"
                    :precision="1"
                    size="small"
                    style="width: 120px"
                  />
                </div>
              </div>

              <!-- 动态变量清单（点击可插入） -->
              <div v-if="currentVariables.length > 0" class="vars-box mb-12">
                <div class="vars-title">
                  动态注入变量占位符（点击变量可追加至 User Prompt 模板，带 <span class="req-star">*</span> 为必填数据项）：
                </div>
                <div class="vars-tags">
                  <el-tooltip
                    v-for="v in currentVariables"
                    :key="v.name"
                    :content="`${v.desc}（示例：${String(v.sample || '').slice(0, 80)}）`"
                    placement="top"
                  >
                    <span class="var-pill" @click="insertVariable(v.name)">
                      <span v-if="v.required" class="req-star">*</span>
                      {{ formatVarToken(v.name) }}
                      <small class="var-desc-inline">{{ v.desc }}</small>
                    </span>
                  </el-tooltip>
                </div>
              </div>

              <div class="field-block mb-12">
                <div class="field-header">
                  <span class="field-title">1. System Prompt（系统角色设定、决策原则与输出红线约束）</span>
                  <span class="char-counter">{{ draft.system_prompt.length }} 字符</span>
                </div>
                <el-input
                  v-model="draft.system_prompt"
                  type="textarea"
                  :rows="7"
                  class="cyber-code-textarea"
                  placeholder="请输入 System Prompt 系统角色与约束规则..."
                />
              </div>

              <div class="field-block mb-12">
                <div class="field-header">
                  <span class="field-title">2. User Prompt 模板（动态业务数据注入格式与输出结构指令）</span>
                  <span class="char-counter">{{ draft.user_prompt_template.length }} 字符</span>
                </div>
                <el-input
                  v-model="draft.user_prompt_template"
                  type="textarea"
                  :rows="10"
                  class="cyber-code-textarea"
                  placeholder="请输入 User Prompt 动态模板..."
                />
              </div>

              <!-- 保存与恢复操作区 -->
              <div class="save-bar">
                <el-input
                  v-model="draft.change_note"
                  size="small"
                  placeholder="填写本次调优变更说明（如：缩短推荐理由至25字内，强化关键岗双证权重）"
                  class="change-note-input"
                  clearable
                />
                <el-button type="primary" size="small" :loading="savingPrompt" @click="handleSavePrompt">
                  保存为新版本并全局生效
                </el-button>
                <el-button size="small" plain @click="resetDraftToCurrent">重置草稿</el-button>
                <el-button type="warning" plain size="small" :loading="restoringDefault" @click="handleRestoreDefault">
                  恢复出厂默认
                </el-button>
              </div>
            </div>
          </el-col>

          <!-- 右侧：AI 辅助诊断优化 + 沙箱在线试运行 -->
          <el-col :span="10">
            <div class="sandbox-panel">
              <!-- 模块1：基于多次运行日志的 AI 自动优化助手 -->
              <div class="ai-opt-box mb-14">
                <div class="sub-box-title">
                  <span>✨ 基于多次运行表现的 AI 诊断与提示词自动优化</span>
                  <el-tag size="small" type="warning" effect="plain">闭环调优</el-tag>
                </div>
                <div class="ai-opt-tip">
                  自动提取近期运行失败或人工标记为「待优化」的样本日志，结合您的优化目标生成改进版提示词草稿。
                </div>
                <div class="ai-opt-row">
                  <el-input
                    v-model="aiOptGoal"
                    size="small"
                    placeholder="输入本次优化诉求（如：严格只输出JSON、推荐理由控制在25字内、强化防疲劳均衡）"
                    clearable
                  />
                  <el-button
                    type="warning"
                    size="small"
                    :loading="aiOptimizing"
                    @click="handleAiOptimize"
                  >
                    AI 诊断优化
                  </el-button>
                </div>

                <div v-if="aiSuggestion" class="ai-suggestion-result">
                  <div class="ais-diag">
                    <b>诊断结论（已分析 {{ aiSuggestion.analyzed_runs }} 条运行样本 · {{ aiSuggestion.model_used }}）：</b>
                    <div class="ais-diag-text">{{ aiSuggestion.diagnosis }}</div>
                  </div>
                  <div class="ais-actions">
                    <el-button type="success" size="small" @click="applyAiSuggestion">
                      一键填入左侧草稿（可立即沙箱验证）
                    </el-button>
                    <el-button size="small" link @click="aiSuggestion = null">收起</el-button>
                  </div>
                </div>
              </div>

              <!-- 模块2：在线沙箱试运行 & 历史真实样本回放 -->
              <div class="sandbox-run-box">
                <div class="sub-box-title">
                  <span>▶ 沙箱在线试运行（保存前实测验证）</span>
                  <el-radio-group v-model="sandboxMode" size="small">
                    <el-radio-button value="sample">示例变量渲染</el-radio-button>
                    <el-radio-button value="replay">真实输入回放</el-radio-button>
                  </el-radio-group>
                </div>

                <div v-if="sandboxMode === 'sample'" class="sandbox-mode-body">
                  <div class="ai-opt-tip">
                    将使用当前左侧编辑中的提示词草稿 + 场景标准示例数据（可按需微调下方变量）调用当前 vLLM 模型实测。
                  </div>
                  <el-collapse v-if="currentVariables.length > 0" class="mb-10 cyber-collapse">
                    <el-collapse-item title="查看 / 自定义沙箱测试变量值" name="vars">
                      <div v-for="v in currentVariables" :key="v.name" class="sb-var-row">
                        <label>{{ formatVarToken(v.name) }} ({{ v.desc }})：</label>
                        <el-input
                          v-model="sandboxVars[v.name]"
                          :type="String(v.sample || '').length > 60 ? 'textarea' : 'text'"
                          :rows="2"
                          size="small"
                        />
                      </div>
                    </el-collapse-item>
                  </el-collapse>
                </div>

                <div v-else class="sandbox-mode-body">
                  <div class="ai-opt-tip">
                    <template v-if="replaySourceLabel">
                      当前已载入样本：<b class="text-cyan">{{ replaySourceLabel }}</b>（使用左侧最新 System Prompt 对同一业务输入重跑对比）
                    </template>
                    <template v-else>
                      可从「多次运行日志」中点击【载入沙箱重跑】，或在下方直接粘贴待回放的完整 User Prompt 输入：
                    </template>
                  </div>
                  <el-input
                    v-model="replayUserPrompt"
                    type="textarea"
                    :rows="5"
                    class="cyber-code-textarea mb-10"
                    placeholder="在此输入或从运行日志载入完整的 User Prompt 真实输入..."
                  />
                </div>

                <div class="sb-trigger-row">
                  <el-button
                    type="success"
                    size="small"
                    style="width: 100%"
                    :loading="sandboxRunning"
                    @click="handleSandboxRun"
                  >
                    使用左侧当前草稿立即试运行验证
                  </el-button>
                </div>

                <!-- 试运行结果展示 -->
                <div v-if="sandboxResult" class="sb-result-card">
                  <div class="sbr-header">
                    <div>
                      <el-tag
                        size="small"
                        :type="
                          sandboxResult.status === 'SUCCESS'
                            ? 'success'
                            : sandboxResult.status === 'PARSE_FAIL'
                              ? 'warning'
                              : 'danger'
                        "
                      >
                        {{ statusLabel(sandboxResult.status) }}
                      </el-tag>
                      <span class="ml-8 text-cyan font-bold">{{ sandboxResult.model_name }}</span>
                    </div>
                    <span class="sbr-latency">耗时: <b>{{ sandboxResult.latency_ms }} ms</b></span>
                  </div>
                  <div class="sbr-summary">{{ sandboxResult.parsed_summary }}</div>
                  <div class="sbr-label">大模型原始输出 (Raw Output)：</div>
                  <pre class="sbr-pre">{{ sandboxResult.raw_output || '(无输出)' }}</pre>
                  <template v-if="sandboxResult.parsed_json">
                    <div class="sbr-label">JSON 结构化提取校验结果：</div>
                    <pre class="sbr-pre json-ok">{{ JSON.stringify(sandboxResult.parsed_json, null, 2) }}</pre>
                  </template>
                </div>
              </div>
            </div>
          </el-col>
        </el-row>
      </div>

      <!-- 子视图 B：多次运行日志与复盘打标 -->
      <div v-show="studioTab === 'runs'">
        <div class="runs-filter-bar mb-12">
          <div class="rf-left">
            <el-select v-model="runFilters.run_source" size="small" style="width: 140px" @change="fetchRunLogs(1)">
              <el-option label="全部调用来源" value="" />
              <el-option label="生产真实运行" value="PRODUCTION" />
              <el-option label="沙箱试运行" value="SANDBOX" />
            </el-select>
            <el-select v-model="runFilters.status" size="small" style="width: 140px" @change="fetchRunLogs(1)">
              <el-option label="全部执行状态" value="" />
              <el-option label="解析通过 (SUCCESS)" value="SUCCESS" />
              <el-option label="解析未过 (PARSE_FAIL)" value="PARSE_FAIL" />
              <el-option label="调用异常 (ERROR)" value="ERROR" />
            </el-select>
            <el-select v-model="runFilters.eval_tag" size="small" style="width: 155px" @change="fetchRunLogs(1)">
              <el-option label="全部复盘标记" value="" />
              <el-option label="待优化样本 (NEEDS_OPT)" value="NEEDS_OPT" />
              <el-option label="效果理想 (GOOD)" value="GOOD" />
              <el-option label="未标记 (UNRATED)" value="UNRATED" />
            </el-select>
            <el-button size="small" type="primary" plain @click="fetchRunLogs(1)">查询记录</el-button>
          </div>
          <div class="rf-tip">
            提示：对表现不理想的运行记录标记为「待优化样本」并备注原因后，切回编辑页点击「AI 诊断优化」即可针对性改进提示词。
          </div>
        </div>

        <el-table :data="runLogs" v-loading="loadingRuns" border stripe style="width: 100%">
          <el-table-column prop="id" label="ID" width="70" align="center" />
          <el-table-column prop="created_at" label="运行时间" width="165" />
          <el-table-column label="版本 / 来源" width="135" align="center">
            <template #default="scope">
              <el-tag size="small" type="info" class="mr-4">v{{ scope.row.version_no }}</el-tag>
              <el-tag size="small" :type="scope.row.run_source === 'PRODUCTION' ? 'primary' : 'warning'" effect="plain">
                {{ scope.row.run_source === 'PRODUCTION' ? '生产' : '沙箱' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="model_name" label="推理模型" width="130" show-overflow-tooltip />
          <el-table-column prop="biz_ref" label="关联业务 / 工单 / 问题" min-width="190" show-overflow-tooltip />
          <el-table-column label="状态" width="105" align="center">
            <template #default="scope">
              <el-tag
                size="small"
                :type="
                  scope.row.status === 'SUCCESS'
                    ? 'success'
                    : scope.row.status === 'PARSE_FAIL'
                      ? 'warning'
                      : 'danger'
                "
              >
                {{ statusLabel(scope.row.status) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="latency_ms" label="耗时" width="95" align="right">
            <template #default="scope">{{ scope.row.latency_ms }} ms</template>
          </el-table-column>
          <el-table-column prop="parsed_summary" label="输出解析摘要" min-width="200" show-overflow-tooltip />
          <el-table-column label="复盘评估标记" width="150" align="center">
            <template #default="scope">
              <el-tag
                size="small"
                :type="
                  scope.row.eval_tag === 'NEEDS_OPT'
                    ? 'danger'
                    : scope.row.eval_tag === 'GOOD'
                      ? 'success'
                      : 'info'
                "
              >
                {{ evalTagLabel(scope.row.eval_tag) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="210" fixed="right" align="center">
            <template #default="scope">
              <el-button type="primary" link size="small" @click="openRunDetail(scope.row)">
                详情 / 打标
              </el-button>
              <el-button type="success" link size="small" @click="loadRunIntoSandbox(scope.row)">
                载入沙箱重跑
              </el-button>
            </template>
          </el-table-column>
        </el-table>

        <div class="pagination-right mt-12">
          <el-pagination
            v-model:current-page="runPage"
            v-model:page-size="runSize"
            :total="runTotal"
            layout="total, prev, pager, next"
            @current-change="fetchRunLogs"
          />
        </div>
      </div>

      <!-- 子视图 C：版本演进历史与一键回滚 -->
      <div v-show="studioTab === 'versions'">
        <el-table :data="versionList" v-loading="loadingVersions" border stripe style="width: 100%">
          <el-table-column label="版本号" width="110" align="center">
            <template #default="scope">
              <el-tag
                size="small"
                :type="scope.row.version_no === currentPrompt.current_version ? 'success' : 'info'"
              >
                v{{ scope.row.version_no }}
                {{ scope.row.version_no === currentPrompt.current_version ? '(当前)' : '' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="change_note" label="版本调优说明" min-width="260" show-overflow-tooltip />
          <el-table-column label="推理参数快照" width="240">
            <template #default="scope">
              Temp: {{ scope.row.temperature }} | MaxTokens: {{ scope.row.max_tokens }} | 超时: {{ scope.row.timeout_sec }}s
            </template>
          </el-table-column>
          <el-table-column prop="created_by" label="发布人" width="130" />
          <el-table-column prop="created_at" label="发布时间" width="175" />
          <el-table-column label="操作" width="210" fixed="right" align="center">
            <template #default="scope">
              <el-button type="primary" link size="small" @click="previewVersion(scope.row)">
                查看提示词全文
              </el-button>
              <el-button
                v-if="scope.row.version_no !== currentPrompt.current_version"
                type="warning"
                link
                size="small"
                @click="handleRollbackVersion(scope.row)"
              >
                回滚至此版本
              </el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>
    </el-card>

    <!-- 弹窗 1：单次运行输入/输出详情对照 & 复盘打标 -->
    <el-dialog v-model="runDetailVisible" title="大模型运行实绩详情与复盘打标" width="880px">
      <div v-if="activeRunLog" class="run-detail-body">
        <div class="rd-meta-bar mb-12">
          <span><b>场景：</b>{{ activeRunLog.prompt_name }} (v{{ activeRunLog.version_no }})</span>
          <span><b>模型：</b>{{ activeRunLog.model_name }}</span>
          <span><b>耗时：</b>{{ activeRunLog.latency_ms }} ms</span>
          <span><b>时间：</b>{{ activeRunLog.created_at }}</span>
        </div>

        <el-row :gutter="14" class="mb-12">
          <el-col :span="12">
            <div class="rd-pane-title">实际发送 System Prompt</div>
            <pre class="rd-pre">{{ activeRunLog.rendered_system_prompt }}</pre>
            <div class="rd-pane-title mt-10">实际发送 User Prompt（含注入业务数据）</div>
            <pre class="rd-pre tall">{{ activeRunLog.rendered_user_prompt }}</pre>
          </el-col>
          <el-col :span="12">
            <div class="rd-pane-title">
              大模型原始输出 (Raw Output) ·
              <span class="text-cyan">{{ activeRunLog.parsed_summary }}</span>
            </div>
            <pre class="rd-pre extra-tall">{{ activeRunLog.raw_output || '(无输出内容)' }}</pre>
          </el-col>
        </el-row>

        <div class="rd-eval-form">
          <div class="font-bold mb-8" style="color: #00f0ff">人工运行复盘标记（支撑多轮迭代调优）：</div>
          <el-form label-width="110px" size="small">
            <el-form-item label="运行效果评价">
              <el-radio-group v-model="evalForm.eval_tag">
                <el-radio-button value="GOOD">效果理想 (GOOD)</el-radio-button>
                <el-radio-button value="NEEDS_OPT">待优化样本 (NEEDS_OPT)</el-radio-button>
                <el-radio-button value="UNRATED">未标记</el-radio-button>
              </el-radio-group>
            </el-form-item>
            <el-form-item label="问题与调优备注">
              <el-input
                v-model="evalForm.eval_note"
                placeholder="记录本次运行发现的问题，例如：推荐理由超过30字、未优先关键岗员工、输出夹带多余解释文字..."
                clearable
              />
            </el-form-item>
          </el-form>
        </div>
      </div>
      <template #footer>
        <el-button size="small" @click="runDetailVisible = false">关闭</el-button>
        <el-button
          v-if="activeRunLog"
          size="small"
          type="success"
          plain
          @click="loadRunIntoSandbox(activeRunLog); runDetailVisible = false"
        >
          载入沙箱重跑对比
        </el-button>
        <el-button size="small" type="primary" :loading="savingEval" @click="handleSaveEval">
          保存复盘标记
        </el-button>
      </template>
    </el-dialog>

    <!-- 弹窗 2：历史版本提示词全文预览 -->
    <el-dialog
      v-model="verPreviewVisible"
      :title="activeVersionSnap ? `历史版本快照预览 — v${activeVersionSnap.version_no}` : '版本预览'"
      width="780px"
    >
      <div v-if="activeVersionSnap">
        <div class="rd-meta-bar mb-12">
          <span><b>变更说明：</b>{{ activeVersionSnap.change_note }}</span>
          <span><b>发布人：</b>{{ activeVersionSnap.created_by }}</span>
          <span><b>时间：</b>{{ activeVersionSnap.created_at }}</span>
        </div>
        <div class="rd-pane-title">System Prompt</div>
        <pre class="rd-pre mb-12">{{ activeVersionSnap.system_prompt }}</pre>
        <div class="rd-pane-title">User Prompt 模板</div>
        <pre class="rd-pre tall">{{ activeVersionSnap.user_prompt_template }}</pre>
      </div>
      <template #footer>
        <el-button size="small" @click="verPreviewVisible = false">关闭</el-button>
        <el-button
          v-if="activeVersionSnap"
          size="small"
          type="primary"
          plain
          @click="loadVersionToDraft(activeVersionSnap)"
        >
          载入编辑器作为修改底稿
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import axios from 'axios'
import { ElMessage, ElMessageBox, ElNotification } from 'element-plus'
import { useUserStore } from '@/store/user'

const userStore = useUserStore()

const prompts = ref<any[]>([])
const loadingPrompts = ref(false)
const selectedCode = ref<string>('DISPATCH_SINGLE')
const studioTab = ref<'editor' | 'runs' | 'versions'>('editor')

const draft = reactive({
  system_prompt: '',
  user_prompt_template: '',
  temperature: 0.2,
  max_tokens: 600,
  timeout_sec: 25.0,
  change_note: ''
})

const savingPrompt = ref(false)
const restoringDefault = ref(false)

// AI 优化与沙箱状态
const aiOptGoal = ref('')
const aiOptimizing = ref(false)
const aiSuggestion = ref<any>(null)

const sandboxMode = ref<'sample' | 'replay'>('sample')
const sandboxVars = reactive<Record<string, string>>({})
const replayUserPrompt = ref('')
const replayLogId = ref<number | null>(null)
const replaySourceLabel = ref('')
const sandboxRunning = ref(false)
const sandboxResult = ref<any>(null)

// 运行日志状态
const runLogs = ref<any[]>([])
const loadingRuns = ref(false)
const runTotal = ref(0)
const runPage = ref(1)
const runSize = ref(10)
const runFilters = reactive({
  run_source: '',
  status: '',
  eval_tag: ''
})

const runDetailVisible = ref(false)
const activeRunLog = ref<any>(null)
const savingEval = ref(false)
const evalForm = reactive({
  eval_tag: 'UNRATED',
  eval_note: ''
})

// 版本历史状态
const versionList = ref<any[]>([])
const loadingVersions = ref(false)
const verPreviewVisible = ref(false)
const activeVersionSnap = ref<any>(null)

const currentPrompt = computed(() => {
  return prompts.value.find((p) => p.prompt_code === selectedCode.value) || prompts.value[0] || null
})

const currentVariables = computed(() => {
  return Array.isArray(currentPrompt.value?.variables_schema) ? currentPrompt.value.variables_schema : []
})

const authHeaders = () => ({
  'X-User-Role': userStore.userInfo?.role || '',
  'X-User-Id': userStore.userInfo?.employee_id || userStore.userInfo?.username || ''
})

const formatVarToken = (name: string) => `{{${name}}}`

const statusLabel = (st: string) => {
  if (st === 'SUCCESS') return '解析通过'
  if (st === 'PARSE_FAIL') return '解析未过'
  return '调用异常'
}

const evalTagLabel = (tag: string) => {
  if (tag === 'NEEDS_OPT') return '待优化样本'
  if (tag === 'GOOD') return '效果理想'
  return '未标记'
}

const syncDraftFromCurrent = () => {
  const cur = currentPrompt.value
  if (!cur) return
  draft.system_prompt = cur.system_prompt || ''
  draft.user_prompt_template = cur.user_prompt_template || ''
  draft.temperature = Number(cur.temperature ?? 0.2)
  draft.max_tokens = Number(cur.max_tokens ?? 600)
  draft.timeout_sec = Number(cur.timeout_sec ?? 25.0)
  draft.change_note = ''

  Object.keys(sandboxVars).forEach((k) => delete sandboxVars[k])
  for (const v of cur.variables_schema || []) {
    if (v?.name) {
      sandboxVars[v.name] = v.sample || ''
    }
  }
}

const fetchPrompts = async (keepDraft = false) => {
  loadingPrompts.value = true
  try {
    const res = await axios.get('/api/v1/llm/prompts', { headers: authHeaders() })
    prompts.value = res.data.prompts || []
    if (prompts.value.length > 0 && !prompts.value.some((p) => p.prompt_code === selectedCode.value)) {
      selectedCode.value = prompts.value[0].prompt_code
    }
    if (!keepDraft) {
      syncDraftFromCurrent()
    }
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '加载大模型提示词清单失败')
  } finally {
    loadingPrompts.value = false
  }
}

const selectPrompt = (code: string) => {
  if (selectedCode.value === code) return
  selectedCode.value = code
  aiSuggestion.value = null
  sandboxResult.value = null
  replayLogId.value = null
  replaySourceLabel.value = ''
  replayUserPrompt.value = ''
  sandboxMode.value = 'sample'
  syncDraftFromCurrent()
  if (studioTab.value === 'runs') {
    fetchRunLogs(1)
  } else if (studioTab.value === 'versions') {
    fetchVersions()
  }
}

const onStudioTabChange = (tab: any) => {
  if (tab === 'runs') {
    fetchRunLogs(1)
  } else if (tab === 'versions') {
    fetchVersions()
  }
}

const insertVariable = (varName: string) => {
  const token = `{{${varName}}}`
  draft.user_prompt_template = `${draft.user_prompt_template}${draft.user_prompt_template.endsWith('\n') ? '' : ' '}${token}`
  ElMessage.success(`已插入占位符 ${token}`)
}

const resetDraftToCurrent = () => {
  syncDraftFromCurrent()
  ElMessage.info('已重置为当前线上生效版本内容')
}

const handleSavePrompt = async () => {
  if (!currentPrompt.value) return
  savingPrompt.value = true
  try {
    const res = await axios.put(
      `/api/v1/llm/prompts/${currentPrompt.value.prompt_code}`,
      {
        system_prompt: draft.system_prompt,
        user_prompt_template: draft.user_prompt_template,
        temperature: draft.temperature,
        max_tokens: draft.max_tokens,
        timeout_sec: draft.timeout_sec,
        change_note: draft.change_note,
        operator: userStore.userInfo?.name || userStore.userInfo?.username || '后台管理员'
      },
      { headers: authHeaders() }
    )
    ElMessage.success(res.data.message || '提示词已保存并生效')
    await fetchPrompts(false)
    if (studioTab.value === 'versions') {
      fetchVersions()
    }
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '保存提示词失败')
  } finally {
    savingPrompt.value = false
  }
}

const handleRestoreDefault = async () => {
  if (!currentPrompt.value) return
  try {
    await ElMessageBox.confirm(
      `确认将【${currentPrompt.value.prompt_name}】恢复为系统出厂默认提示词吗？（当前版本仍会保留在版本历史中，可随时回滚）`,
      '恢复默认提示词',
      { type: 'warning' }
    )
    restoringDefault.value = true
    const res = await axios.post(
      `/api/v1/llm/prompts/${currentPrompt.value.prompt_code}/restore`,
      {
        target: 'DEFAULT',
        operator: userStore.userInfo?.name || userStore.userInfo?.username || '后台管理员'
      },
      { headers: authHeaders() }
    )
    ElMessage.success(res.data.message || '已恢复默认提示词')
    await fetchPrompts(false)
  } catch (e: any) {
    if (e !== 'cancel') {
      ElMessage.error(e?.response?.data?.error || '恢复默认提示词失败')
    }
  } finally {
    restoringDefault.value = false
  }
}

const handleSandboxRun = async () => {
  if (!currentPrompt.value) return
  if (sandboxMode.value === 'replay' && !replayUserPrompt.value.trim()) {
    ElMessage.warning('请先从运行日志载入回放样本，或输入待回放的 User Prompt 内容')
    return
  }
  sandboxRunning.value = true
  try {
    const payload: any = {
      system_prompt: draft.system_prompt,
      user_prompt_template: draft.user_prompt_template,
      temperature: draft.temperature,
      max_tokens: draft.max_tokens,
      timeout_sec: draft.timeout_sec
    }
    if (sandboxMode.value === 'replay') {
      payload.override_user_prompt = replayUserPrompt.value
      if (replayLogId.value) {
        payload.replay_log_id = replayLogId.value
      }
    } else {
      payload.variables = { ...sandboxVars }
    }
    const res = await axios.post(
      `/api/v1/llm/prompts/${currentPrompt.value.prompt_code}/sandbox-run`,
      payload,
      { headers: authHeaders() }
    )
    sandboxResult.value = res.data
    await fetchPrompts(true)
    if (res.data.success) {
      ElNotification({
        title: '沙箱试运行验证通过',
        message: `${res.data.parsed_summary} (${res.data.latency_ms}ms)`,
        type: 'success'
      })
    } else {
      ElNotification({
        title: '沙箱试运行发现问题',
        message: res.data.parsed_summary || '输出未通过校验，请继续调整提示词',
        type: 'warning'
      })
    }
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '沙箱试运行失败')
  } finally {
    sandboxRunning.value = false
  }
}

const handleAiOptimize = async () => {
  if (!currentPrompt.value) return
  aiOptimizing.value = true
  try {
    const res = await axios.post(
      `/api/v1/llm/prompts/${currentPrompt.value.prompt_code}/ai-optimize`,
      { optimization_goal: aiOptGoal.value },
      { headers: authHeaders(), timeout: 60000 }
    )
    aiSuggestion.value = res.data
    ElMessage.success('AI 已完成运行样本诊断并生成优化草稿')
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || 'AI 生成优化建议失败，请检查 vLLM 模型连通状态')
  } finally {
    aiOptimizing.value = false
  }
}

const applyAiSuggestion = () => {
  if (!aiSuggestion.value) return
  draft.system_prompt = aiSuggestion.value.optimized_system_prompt
  draft.user_prompt_template = aiSuggestion.value.optimized_user_prompt_template
  if (aiSuggestion.value.recommended_temperature != null) {
    draft.temperature = Number(aiSuggestion.value.recommended_temperature)
  }
  draft.change_note = `AI辅助调优：${(aiOptGoal.value || aiSuggestion.value.diagnosis || '').slice(0, 60)}`
  ElMessage.success('已将优化草稿填入左侧编辑器，建议先在下方点击【沙箱试运行验证】后再保存发布')
}

const fetchRunLogs = async (page = runPage.value) => {
  if (!currentPrompt.value) return
  runPage.value = page
  loadingRuns.value = true
  try {
    const res = await axios.get('/api/v1/llm/prompts/runs', {
      params: {
        prompt_code: currentPrompt.value.prompt_code,
        run_source: runFilters.run_source,
        status: runFilters.status,
        eval_tag: runFilters.eval_tag,
        page: runPage.value,
        size: runSize.value
      },
      headers: authHeaders()
    })
    runLogs.value = res.data.records || []
    runTotal.value = res.data.total || 0
  } catch {
    ElMessage.error('获取运行实绩记录失败')
  } finally {
    loadingRuns.value = false
  }
}

const openRunDetail = (row: any) => {
  activeRunLog.value = row
  evalForm.eval_tag = row.eval_tag || 'UNRATED'
  evalForm.eval_note = row.eval_note || ''
  runDetailVisible.value = true
}

const handleSaveEval = async () => {
  if (!activeRunLog.value) return
  savingEval.value = true
  try {
    await axios.put(
      `/api/v1/llm/prompts/runs/${activeRunLog.value.id}/evaluate`,
      {
        eval_tag: evalForm.eval_tag,
        eval_note: evalForm.eval_note
      },
      { headers: authHeaders() }
    )
    ElMessage.success('运行样本复盘标记已保存')
    runDetailVisible.value = false
    fetchRunLogs(runPage.value)
    fetchPrompts(true)
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '保存复盘标记失败')
  } finally {
    savingEval.value = false
  }
}

const loadRunIntoSandbox = (row: any) => {
  studioTab.value = 'editor'
  sandboxMode.value = 'replay'
  replayLogId.value = row.id
  replaySourceLabel.value = `记录 #${row.id} · ${row.biz_ref || '历史调用'} (v${row.version_no})`
  replayUserPrompt.value = row.rendered_user_prompt || ''
  ElMessage.success(`已将运行记录 #${row.id} 的真实业务输入载入沙箱，修改左侧提示词后即可重跑对比`)
}

const fetchVersions = async () => {
  if (!currentPrompt.value) return
  loadingVersions.value = true
  try {
    const res = await axios.get(`/api/v1/llm/prompts/${currentPrompt.value.prompt_code}/versions`, {
      headers: authHeaders()
    })
    versionList.value = res.data.versions || []
  } catch {
    ElMessage.error('加载历史版本列表失败')
  } finally {
    loadingVersions.value = false
  }
}

const previewVersion = (row: any) => {
  activeVersionSnap.value = row
  verPreviewVisible.value = true
}

const loadVersionToDraft = (snap: any) => {
  draft.system_prompt = snap.system_prompt || ''
  draft.user_prompt_template = snap.user_prompt_template || ''
  draft.temperature = Number(snap.temperature ?? 0.2)
  draft.max_tokens = Number(snap.max_tokens ?? 600)
  draft.timeout_sec = Number(snap.timeout_sec ?? 25.0)
  draft.change_note = `基于历史版本 v${snap.version_no} 二次调优`
  verPreviewVisible.value = false
  studioTab.value = 'editor'
  ElMessage.success(`已将 v${snap.version_no} 载入编辑器草稿`)
}

const handleRollbackVersion = async (row: any) => {
  if (!currentPrompt.value) return
  try {
    await ElMessageBox.confirm(
      `确认将提示词回滚至历史版本 v${row.version_no} 吗？`,
      '回滚历史版本',
      { type: 'warning' }
    )
    const res = await axios.post(
      `/api/v1/llm/prompts/${currentPrompt.value.prompt_code}/restore`,
      {
        target: 'VERSION',
        version_no: row.version_no,
        operator: userStore.userInfo?.name || userStore.userInfo?.username || '后台管理员'
      },
      { headers: authHeaders() }
    )
    ElMessage.success(res.data.message || '版本回滚成功')
    await fetchPrompts(false)
    await fetchVersions()
  } catch (e: any) {
    if (e !== 'cancel') {
      ElMessage.error(e?.response?.data?.error || '回滚版本失败')
    }
  }
}

const refreshAll = async () => {
  await fetchPrompts(true)
  if (studioTab.value === 'runs') {
    await fetchRunLogs(runPage.value)
  } else if (studioTab.value === 'versions') {
    await fetchVersions()
  }
}

defineExpose({
  refreshAll
})

onMounted(() => {
  fetchPrompts(false)
})
</script>

<style scoped>
.prompt-manager-wrap {
  margin-top: 6px;
}
.pm-section-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
  padding: 8px 12px;
  background: linear-gradient(90deg, rgba(0, 240, 255, 0.12), rgba(8, 28, 66, 0.4));
  border-left: 3px solid #00f0ff;
  border-radius: 4px;
}
.pm-cyber-title {
  font-size: 15px;
  font-weight: 700;
  color: #ffffff;
  letter-spacing: 0.4px;
}
.ml-8 {
  margin-left: 8px;
}
.ml-12 {
  margin-left: 12px;
}
.mr-4 {
  margin-right: 4px;
}
.mb-8 {
  margin-bottom: 8px;
}
.mb-10 {
  margin-bottom: 10px;
}
.mb-12 {
  margin-bottom: 12px;
}
.mb-14 {
  margin-bottom: 14px;
}
.mb-16 {
  margin-bottom: 16px;
}
.mt-10 {
  margin-top: 10px;
}
.mt-12 {
  margin-top: 12px;
}
.font-bold {
  font-weight: 600;
}
.text-cyan {
  color: #00f0ff;
}
.text-green {
  color: #4ade80;
}
.text-amber {
  color: #fbbf24;
}
.text-danger {
  color: #f87171;
}
.text-muted {
  color: #64748b;
}

/* 顶部4卡片 */
.prompt-overview-card {
  background: rgba(8, 28, 66, 0.85);
  border: 1px solid #1e4b94;
  border-radius: 6px;
  padding: 12px 14px;
  cursor: pointer;
  transition: all 0.2s ease;
}
.prompt-overview-card:hover {
  border-color: #38bdf8;
  transform: translateY(-1px);
}
.prompt-overview-card.active {
  border-color: #00f0ff;
  background: linear-gradient(180deg, rgba(0, 180, 255, 0.18) 0%, rgba(8, 28, 66, 0.94) 100%);
  box-shadow: 0 0 14px rgba(0, 240, 255, 0.2);
}
.poc-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 6px;
}
.poc-module {
  font-size: 12px;
  color: #93c5fd;
}
.poc-badges {
  display: flex;
  gap: 5px;
}
.poc-name {
  font-size: 14px;
  font-weight: 700;
  color: #f8fafc;
  margin-bottom: 2px;
}
.poc-code {
  font-size: 11px;
  color: #64748b;
  font-family: Consolas, Monaco, monospace;
  margin-bottom: 10px;
}
.poc-metrics {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 6px;
  padding-top: 8px;
  border-top: 1px dashed rgba(30, 75, 148, 0.8);
}
.poc-metric-box {
  text-align: center;
}
.pm-lbl {
  font-size: 11px;
  color: #93c5fd;
}
.pm-val {
  font-size: 13px;
  font-weight: 700;
  color: #e2e8f0;
  margin-top: 2px;
}

/* 工作台卡片 */
.studio-card {
  background: rgba(8, 28, 66, 0.88);
  border: 1px solid #1e4b94;
}
.studio-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.sh-name {
  font-size: 15px;
  font-weight: 700;
  color: #00f0ff;
}
.sh-meta {
  font-size: 12px;
  color: #93c5fd;
}
.scene-desc-banner {
  background: rgba(5, 18, 46, 0.78);
  border: 1px solid rgba(30, 75, 148, 0.85);
  border-radius: 4px;
  padding: 10px 14px;
  font-size: 13px;
  color: #cbd5e1;
  line-height: 1.6;
}
.call-entry-line {
  font-size: 12px;
  color: #93c5fd;
  margin-top: 2px;
}
.call-entry-line code {
  color: #38bdf8;
  font-family: Consolas, Monaco, monospace;
}

.param-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  align-items: center;
  background: rgba(5, 18, 46, 0.65);
  padding: 8px 12px;
  border-radius: 4px;
  border: 1px solid rgba(30, 75, 148, 0.65);
}
.param-item {
  display: flex;
  align-items: center;
  gap: 6px;
}
.param-lbl {
  font-size: 12px;
  color: #93c5fd;
}

.vars-box {
  background: rgba(6, 22, 56, 0.8);
  border: 1px dashed #1e4b94;
  border-radius: 4px;
  padding: 8px 12px;
}
.vars-title {
  font-size: 12px;
  color: #93c5fd;
  margin-bottom: 6px;
}
.vars-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.var-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: 4px;
  background: rgba(0, 240, 255, 0.1);
  border: 1px solid rgba(0, 240, 255, 0.35);
  color: #00f0ff;
  font-size: 12px;
  font-family: Consolas, Monaco, monospace;
  cursor: pointer;
  transition: all 0.15s;
}
.var-pill:hover {
  background: rgba(0, 240, 255, 0.24);
}
.var-desc-inline {
  color: #cbd5e1;
  font-family: 'PingFang SC', 'Microsoft YaHei', sans-serif;
}
.req-star {
  color: #f87171;
  font-weight: 700;
}

.field-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 6px;
}
.field-title {
  font-size: 13px;
  font-weight: 600;
  color: #e2e8f0;
}
.char-counter {
  font-size: 12px;
  color: #64748b;
}
.cyber-code-textarea :deep(textarea) {
  font-family: Consolas, 'Courier New', 'PingFang SC', 'Microsoft YaHei', monospace;
  font-size: 13px;
  line-height: 1.55;
  background: rgba(4, 13, 34, 0.92) !important;
  color: #f1f5f9 !important;
  border-color: #1e4b94 !important;
}

.save-bar {
  display: flex;
  gap: 8px;
  align-items: center;
}
.change-note-input {
  flex: 1;
}

/* 右侧 AI 调优与沙箱 */
.ai-opt-box,
.sandbox-run-box {
  background: rgba(5, 18, 46, 0.82);
  border: 1px solid #1e4b94;
  border-radius: 6px;
  padding: 12px;
}
.sub-box-title {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 13px;
  font-weight: 700;
  color: #f8fafc;
  margin-bottom: 6px;
}
.ai-opt-tip {
  font-size: 12px;
  color: #93c5fd;
  line-height: 1.5;
  margin-bottom: 8px;
}
.ai-opt-row {
  display: flex;
  gap: 8px;
}
.ai-suggestion-result {
  margin-top: 10px;
  padding: 10px;
  background: rgba(251, 191, 36, 0.08);
  border: 1px solid rgba(251, 191, 36, 0.4);
  border-radius: 4px;
}
.ais-diag {
  font-size: 12px;
  color: #fde68a;
  line-height: 1.55;
}
.ais-diag-text {
  margin-top: 4px;
  color: #f8fafc;
  white-space: pre-wrap;
}
.ais-actions {
  margin-top: 8px;
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.sb-var-row {
  margin-bottom: 8px;
}
.sb-var-row label {
  display: block;
  font-size: 12px;
  color: #93c5fd;
  margin-bottom: 3px;
}
.sb-result-card {
  margin-top: 12px;
  padding: 10px;
  background: rgba(3, 10, 26, 0.92);
  border: 1px solid #1e4b94;
  border-radius: 4px;
}
.sbr-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 6px;
}
.sbr-latency {
  font-size: 12px;
  color: #93c5fd;
}
.sbr-summary {
  font-size: 12px;
  color: #fbbf24;
  margin-bottom: 6px;
}
.sbr-label {
  font-size: 12px;
  color: #93c5fd;
  margin: 6px 0 4px;
}
.sbr-pre {
  margin: 0;
  padding: 8px;
  max-height: 170px;
  overflow: auto;
  background: rgba(7, 20, 48, 0.9);
  border: 1px solid rgba(30, 75, 148, 0.65);
  border-radius: 4px;
  color: #e2e8f0;
  font-size: 12px;
  font-family: Consolas, Monaco, monospace;
  white-space: pre-wrap;
  word-break: break-all;
}
.sbr-pre.json-ok {
  border-color: rgba(74, 222, 128, 0.45);
  color: #bbf7d0;
}

/* 运行日志区 */
.runs-filter-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.rf-left {
  display: flex;
  gap: 8px;
  align-items: center;
}
.rf-tip {
  font-size: 12px;
  color: #93c5fd;
}
.pagination-right {
  display: flex;
  justify-content: flex-end;
}

/* 弹窗详情 */
.rd-meta-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 18px;
  padding: 8px 12px;
  background: rgba(8, 28, 66, 0.85);
  border-radius: 4px;
  font-size: 13px;
  color: #cbd5e1;
}
.rd-pane-title {
  font-size: 12px;
  font-weight: 700;
  color: #93c5fd;
  margin-bottom: 4px;
}
.rd-pre {
  margin: 0;
  padding: 10px;
  max-height: 140px;
  overflow: auto;
  background: rgba(4, 13, 34, 0.95);
  border: 1px solid #1e4b94;
  border-radius: 4px;
  color: #e2e8f0;
  font-size: 12px;
  line-height: 1.5;
  font-family: Consolas, Monaco, monospace;
  white-space: pre-wrap;
  word-break: break-all;
}
.rd-pre.tall {
  max-height: 220px;
}
.rd-pre.extra-tall {
  max-height: 385px;
}
.rd-eval-form {
  padding: 12px;
  background: rgba(8, 28, 66, 0.72);
  border: 1px solid #1e4b94;
  border-radius: 4px;
}
</style>
