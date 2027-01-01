<template>
  <div class="data-container">
    <el-card shadow="hover" class="data-card">
      <el-tabs v-model="activeTab" @tab-change="handleTabChange">

        <!-- 物料档案 -->
        <el-tab-pane label="物料档案" name="materials">
          <div class="filter-bar">
            <el-select v-model="factoryFilters.materials" placeholder="全部工厂" clearable style="width: 130px" class="mr-10" @change="resetPageAndFetch">
              <el-option v-for="f in factories" :key="f" :label="`工厂 ${f}`" :value="f" />
            </el-select>
            <el-select v-model="sourceFilters.materials" placeholder="数据来源" clearable style="width: 115px" class="mr-10" @change="resetPageAndFetch">
              <el-option label="SAP同步" value="SAP" />
              <el-option label="手工导入" value="MANUAL" />
            </el-select>
            <el-select v-model="materialWorkshopFilter" placeholder="全部所属车间" clearable filterable style="width: 145px" class="mr-10" @change="resetPageAndFetch">
              <el-option label="未维护车间" value="__UNMAPPED__" />
              <el-option v-for="w in empWorkshops" :key="w" :label="w" :value="w" />
            </el-select>
            <el-input v-model="filters.materials" placeholder="物料编码/描述/规格/物料组" clearable style="width: 240px" class="mr-10" @keyup.enter="resetPageAndFetch" />
            <el-button type="primary" @click="resetPageAndFetch">查询</el-button>
            <el-button type="warning" plain class="mr-10" @click="handleDownloadTemplate(activeTab)">下载导入模板</el-button>
            <el-upload :action="'/api/v1/data/materials/import'" :show-file-list="false" :before-upload="beforeImport" :on-success="handleImportSuccess" :on-error="handleImportError" class="ml-auto mr-10">
              <el-button type="success" plain>Excel 导入</el-button>
            </el-upload>
            <el-button type="info" plain @click="handleExport('materials')">Excel 导出</el-button>
          </div>
          <el-table :data="tableData.materials" v-loading="loading" border stripe height="calc(100vh - 300px)">
            <el-table-column prop="factory_no" label="工厂" width="80" fixed />
            <el-table-column prop="material_code" label="物料编码" width="145" fixed />
            <el-table-column prop="material_desc" label="物料描述" min-width="210" show-overflow-tooltip fixed />
            <el-table-column prop="workshop_code" label="所属车间" width="120" align="center">
              <template #default="scope">
                <el-tag v-if="scope.row.workshop_code" size="small" type="primary" effect="plain">{{ scope.row.workshop_code }}</el-tag>
                <span v-else style="color: #909399">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="efficiency_coefficient" label="效率系数" width="90" align="center">
              <template #default="scope">
                <el-tag v-if="scope.row.efficiency_coefficient != null && scope.row.efficiency_coefficient !== ''" size="small" type="success" effect="plain">{{ scope.row.efficiency_coefficient }}</el-tag>
                <span v-else style="color: #909399">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="dimension" label="大小/量纲" width="140" show-overflow-tooltip />
            <el-table-column prop="base_uom" label="基本单位" width="85" align="center" />
            <el-table-column prop="material_type" label="物料类型" width="95" align="center" />
            <el-table-column prop="material_group_code" label="物料组" width="100" />
            <el-table-column prop="material_group_desc" label="物料组描述" width="140" show-overflow-tooltip />
            <el-table-column prop="purchase_type" label="采购类型" width="85" align="center" />
            <el-table-column prop="special_purchase_type" label="特殊采购" width="85" align="center" />
            <el-table-column prop="plant_status" label="工厂状态" width="95" align="center" />
            <el-table-column prop="inspection_required" label="需检验" width="75" align="center">
              <template #default="scope">
                <el-tag size="small" :type="scope.row.inspection_required ? 'warning' : 'info'">
                  {{ scope.row.inspection_required ? '是' : '否' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="is_deleted_in_sap" label="SAP删除" width="85" align="center">
              <template #default="scope">
                <el-tag v-if="scope.row.is_deleted_in_sap" size="small" type="danger">已删</el-tag>
                <span v-else style="color: #909399">正常</span>
              </template>
            </el-table-column>
            <el-table-column prop="safety_stock" label="安全库存" width="95" align="right" />
            <el-table-column prop="min_shelf_life" label="最小寿命" width="90" align="right" />
            <el-table-column prop="total_shelf_life" label="总寿命" width="85" align="right" />
            <el-table-column prop="time_unit" label="时间单位" width="85" align="center" />
            <el-table-column prop="serial_number_profile" label="序列号参数" width="105" />
            <el-table-column prop="valid_from" label="创建日期" width="110" />
            <el-table-column prop="sap_change_date" label="修改日期" width="110" />
            <el-table-column prop="data_source" label="来源" width="80" align="center">
              <template #default="scope">
                <el-tag size="small" :type="scope.row.data_source === 'SAP' ? 'primary' : 'info'">
                  {{ scope.row.data_source === 'SAP' ? 'SAP' : '手工' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="76" align="center" fixed="right">
              <template #default="scope">
                <el-button type="primary" link size="small" @click="openMaterialEditDialog(scope.row)">编辑</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-container">
            <el-pagination v-model:current-page="pages.materials" v-model:page-size="pageSizes.materials" :page-sizes="pageSizeOptions" :total="totals.materials" layout="total, sizes, prev, pager, next, jumper" @size-change="handleSizeChange" @current-change="fetchData" />
          </div>
        </el-tab-pane>

        <!-- 工序档案 -->
        <el-tab-pane label="工序档案" name="processes">
          <div class="filter-bar">
            <el-select v-model="factoryFilters.processes" placeholder="全部工厂" clearable style="width: 130px" class="mr-10" @change="resetPageAndFetch">
              <el-option v-for="f in factories" :key="f" :label="`工厂 ${f}`" :value="f" />
            </el-select>
            <el-select v-model="sourceFilters.processes" placeholder="数据来源" clearable style="width: 115px" class="mr-10" @change="resetPageAndFetch">
              <el-option label="SAP同步" value="SAP" />
              <el-option label="手工导入" value="MANUAL" />
            </el-select>
            <el-input v-model="filters.processes" placeholder="工序编码/名称/工作中心/标准文本码/工艺路线/物料" clearable style="width: 310px" class="mr-10" @keyup.enter="resetPageAndFetch" @clear="resetPageAndFetch" />
            <el-button type="primary" @click="resetPageAndFetch">查询</el-button>
            <el-button type="warning" plain class="mr-10" @click="handleDownloadTemplate(activeTab)">下载导入模板</el-button>
            <el-upload :action="'/api/v1/data/processes/import'" :show-file-list="false" :before-upload="beforeImport" :on-success="handleImportSuccess" :on-error="handleImportError" class="ml-auto mr-10">
              <el-button type="success" plain>Excel 导入</el-button>
            </el-upload>
            <el-button type="info" plain @click="handleExport('processes')">Excel 导出</el-button>
          </div>
          <el-table :data="tableData.processes" v-loading="loading" border stripe height="calc(100vh - 300px)">
            <el-table-column prop="factory_no" label="工厂" width="80" fixed />
            <el-table-column prop="process_code" label="标准工序编码" width="210" fixed />
            <el-table-column prop="process_name" label="工序名称/描述" min-width="170" show-overflow-tooltip />
            <el-table-column prop="work_center_code" label="工作中心" width="110" />
            <el-table-column prop="work_center_name" label="工作中心描述" width="150" show-overflow-tooltip />
            <el-table-column prop="standard_text_key" label="标准文本码" width="115" />
            <el-table-column prop="standard_time_min" label="参考工时(分)" width="115" align="right" />
            <el-table-column prop="standard_time_sec" label="参考工时(秒)" width="115" align="right" />
            <el-table-column prop="control_key" label="控制码" width="85" align="center" />
            <el-table-column prop="unit" label="单位" width="75" align="center" />
            <el-table-column prop="required_skills" label="所需技能" min-width="160">
              <template #default="scope">
                <template v-if="Array.isArray(scope.row.required_skills)">
                  <el-tag v-for="s in scope.row.required_skills" :key="s" size="small" class="mr-5">{{ s }}</el-tag>
                </template>
                <span v-else>{{ scope.row.required_skills || '-' }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="data_source" label="来源" width="80" align="center">
              <template #default="scope">
                <el-tag size="small" :type="scope.row.data_source === 'SAP' ? 'primary' : 'info'">
                  {{ scope.row.data_source === 'SAP' ? 'SAP' : '手工' }}
                </el-tag>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-container">
            <el-pagination v-model:current-page="pages.processes" v-model:page-size="pageSizes.processes" :page-sizes="pageSizeOptions" :total="totals.processes" layout="total, sizes, prev, pager, next, jumper" @size-change="handleSizeChange" @current-change="fetchData" />
          </div>
        </el-tab-pane>

        <!-- 工艺路线档案 -->
        <el-tab-pane label="工艺路线档案" name="routings">
          <div class="filter-bar">
            <el-select v-model="factoryFilters.routings" placeholder="全部工厂" clearable style="width: 130px" class="mr-10" @change="resetPageAndFetch">
              <el-option v-for="f in factories" :key="f" :label="`工厂 ${f}`" :value="f" />
            </el-select>
            <el-select v-model="sourceFilters.routings" placeholder="数据来源" clearable style="width: 115px" class="mr-10" @change="resetPageAndFetch">
              <el-option label="SAP同步" value="SAP" />
              <el-option label="手工导入" value="MANUAL" />
            </el-select>
            <el-input v-model="filters.routings" placeholder="物料编码/路线编码/SAP路线组/来源订单" clearable style="width: 280px" class="mr-10" @keyup.enter="resetPageAndFetch" />
            <el-button type="primary" @click="resetPageAndFetch">查询</el-button>
            <el-button type="primary" plain class="mr-10" @click="openPlmLink">🔗 PLM 工艺/SOP</el-button>
            <el-button type="warning" plain class="mr-10" @click="handleDownloadTemplate(activeTab)">下载导入模板</el-button>
            <el-upload :action="'/api/v1/data/routings/import'" :show-file-list="false" :before-upload="beforeImport" :on-success="handleImportSuccess" :on-error="handleImportError" class="ml-auto mr-10">
              <el-button type="success" plain>Excel 导入</el-button>
            </el-upload>
            <el-button type="info" plain @click="handleExport('routings')">Excel 导出</el-button>
          </div>
          <el-table :data="tableData.routings" v-loading="loading" border stripe height="calc(100vh - 300px)">
            <el-table-column prop="factory_no" label="工厂" width="80" fixed />
            <el-table-column prop="material_code" label="父件物料编码" width="150" fixed />
            <el-table-column prop="routing_code" label="路线编码" width="190" />
            <el-table-column prop="sap_routing_code" label="SAP工艺路线组" width="135" />
            <el-table-column prop="group_counter" label="计数器" width="80" align="center" />
            <el-table-column prop="version" label="版本" width="85" align="center" />
            <el-table-column prop="routing_name" label="路线名称" min-width="180" show-overflow-tooltip />
            <el-table-column prop="source_order_no" label="提炼来源订单号" width="140" />
            <el-table-column prop="data_source" label="来源" width="80" align="center">
              <template #default="scope">
                <el-tag size="small" :type="scope.row.data_source === 'SAP' ? 'primary' : 'info'">
                  {{ scope.row.data_source === 'SAP' ? 'SAP' : '手工' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="120" fixed="right" align="center">
              <template #default="scope">
                <el-button type="primary" link size="small" @click="openRoutingDetail(scope.row)">查看工序流</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-container">
            <el-pagination v-model:current-page="pages.routings" v-model:page-size="pageSizes.routings" :page-sizes="pageSizeOptions" :total="totals.routings" layout="total, sizes, prev, pager, next, jumper" @size-change="handleSizeChange" @current-change="fetchData" />
          </div>
        </el-tab-pane>

        <!-- BOM档案 -->
        <el-tab-pane label="BOM档案" name="boms">
          <div class="filter-bar">
            <el-select v-model="factoryFilters.boms" placeholder="全部工厂" clearable style="width: 130px" class="mr-10" @change="resetPageAndFetch">
              <el-option v-for="f in factories" :key="f" :label="`工厂 ${f}`" :value="f" />
            </el-select>
            <el-select v-model="sourceFilters.boms" placeholder="数据来源" clearable style="width: 115px" class="mr-10" @change="resetPageAndFetch">
              <el-option label="SAP同步" value="SAP" />
              <el-option label="手工导入" value="MANUAL" />
            </el-select>
            <el-input v-model="filters.boms" placeholder="父件编码/子件编码/替代组/来源订单" clearable style="width: 260px" class="mr-10" @keyup.enter="resetPageAndFetch" />
            <el-button type="primary" @click="resetPageAndFetch">查询</el-button>
            <el-button type="warning" plain class="mr-10" @click="handleDownloadTemplate(activeTab)">下载导入模板</el-button>
            <el-upload :action="'/api/v1/data/boms/import'" :show-file-list="false" :before-upload="beforeImport" :on-success="handleImportSuccess" :on-error="handleImportError" class="ml-auto mr-10">
              <el-button type="success" plain>Excel 导入</el-button>
            </el-upload>
            <el-button type="info" plain @click="handleExport('boms')">Excel 导出</el-button>
          </div>
          <el-table :data="tableData.boms" v-loading="loading" border stripe height="calc(100vh - 300px)">
            <el-table-column prop="factory_no" label="工厂" width="80" fixed />
            <el-table-column prop="product_code" label="父件编码" width="145" fixed />
            <el-table-column prop="operation_line" label="投料工序行" width="100" align="center" />
            <el-table-column prop="component_line" label="组件行号" width="90" align="center" />
            <el-table-column prop="component_code" label="子件编码" width="145" fixed />
            <el-table-column prop="quantity" label="单件标准用量" width="130" align="right">
              <template #default="scope">
                <span>{{ formatQty(scope.row.quantity) }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="unit" label="单位" width="75" align="center" />
            <el-table-column prop="alt_group" label="替代同行组" width="115" align="center">
              <template #default="scope">
                <el-tag v-if="scope.row.alt_group" size="small" type="warning">{{ scope.row.alt_group }}</el-tag>
                <span v-else style="color: #c0c4cc">-</span>
              </template>
            </el-table-column>
            <el-table-column label="特殊标识" width="155" align="center">
              <template #default="scope">
                <el-tag v-if="scope.row.is_alternative" size="small" type="info" class="mr-5">备选替代</el-tag>
                <el-tag v-if="scope.row.is_phantom" size="small" type="danger" class="mr-5">虚拟件</el-tag>
                <el-tag v-if="scope.row.is_backflush" size="small" type="success">反冲</el-tag>
                <span v-if="!scope.row.is_alternative && !scope.row.is_phantom && !scope.row.is_backflush" style="color: #c0c4cc">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="storage_location" label="发料库位" width="95" align="center" />
            <el-table-column prop="source_order_no" label="来源订单号" width="135" />
            <el-table-column prop="data_source" label="来源" width="80" align="center">
              <template #default="scope">
                <el-tag size="small" :type="scope.row.data_source === 'SAP' ? 'primary' : 'info'">
                  {{ scope.row.data_source === 'SAP' ? 'SAP' : '手工' }}
                </el-tag>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-container">
            <el-pagination v-model:current-page="pages.boms" v-model:page-size="pageSizes.boms" :page-sizes="pageSizeOptions" :total="totals.boms" layout="total, sizes, prev, pager, next, jumper" @size-change="handleSizeChange" @current-change="fetchData" />
          </div>
        </el-tab-pane>

        <!-- 物料组档案 -->
        <el-tab-pane label="物料组档案" name="material-groups">
          <div class="filter-bar">
            <el-input v-model="filters['material-groups']" placeholder="物料组编码/名称" clearable style="width: 220px" class="mr-10" @keyup.enter="resetPageAndFetch" />
            <el-button type="primary" @click="resetPageAndFetch">查询</el-button>
            <el-button type="warning" plain class="mr-10" @click="handleDownloadTemplate(activeTab)">下载导入模板</el-button>
            <el-upload :action="'/api/v1/data/material-groups/import'" :show-file-list="false" :before-upload="beforeImport" :on-success="handleImportSuccess" :on-error="handleImportError" class="ml-auto mr-10">
              <el-button type="success" plain>Excel 导入</el-button>
            </el-upload>
            <el-button type="info" plain @click="handleExport('material-groups')">Excel 导出</el-button>
          </div>
          <el-table :data="tableData['material-groups']" v-loading="loading" border stripe height="calc(100vh - 300px)">
            <el-table-column prop="group_code" label="本地/SAP物料组编码" width="180" />
            <el-table-column prop="sap_group_code" label="SAP对照码" width="160" />
            <el-table-column prop="group_name" label="物料组名称" />
            <el-table-column prop="data_source" label="来源" width="90" align="center">
              <template #default="scope">
                <el-tag size="small" :type="scope.row.data_source === 'SAP' ? 'primary' : 'info'">
                  {{ scope.row.data_source === 'SAP' ? 'SAP' : '手工' }}
                </el-tag>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-container">
            <el-pagination v-model:current-page="pages['material-groups']" v-model:page-size="pageSizes['material-groups']" :page-sizes="pageSizeOptions" :total="totals['material-groups']" layout="total, sizes, prev, pager, next, jumper" @size-change="handleSizeChange" @current-change="fetchData" />
          </div>
        </el-tab-pane>

        <!-- 生产订单记录 -->
        <el-tab-pane label="生产订单记录" name="production-orders">
          <div class="filter-bar">
            <el-select v-model="factoryFilters['production-orders']" placeholder="全部工厂" clearable style="width: 100px" class="mr-10" @change="resetPageAndFetch">
              <el-option v-for="f in factories" :key="f" :label="f" :value="f" />
            </el-select>
            <el-select v-model="poWorkshopFilter" placeholder="全部车间" clearable style="width: 122px" class="mr-10" @change="resetPageAndFetch">
              <el-option v-for="w in empWorkshops" :key="w" :label="w" :value="w" />
            </el-select>
            <el-date-picker
              v-model="poDateRange"
              type="daterange"
              range-separator="~"
              start-placeholder="开始日期"
              end-placeholder="结束日期"
              value-format="YYYY-MM-DD"
              style="width: 225px"
              class="mr-10"
              @change="resetPageAndFetch"
            />
            <el-select v-model="poStatusFilter" placeholder="全部状态" clearable style="width: 122px" class="mr-10" @change="resetPageAndFetch">
              <el-option label="已建立 (CRTD)" value="CREATED" />
              <el-option label="已释放 (REL)" value="RELEASED" />
              <el-option label="已发料 (GMPS)" value="MATERIAL_ISSUED" />
              <el-option label="生产中 (PCNF)" value="IN_PROGRESS" />
              <el-option label="部分交货 (PDLV)" value="PARTIAL_DLV" />
              <el-option label="已确认 (CNF)" value="CONFIRMED" />
              <el-option label="已交货 (DLV)" value="DELIVERED" />
              <el-option label="技术性完成 (TECO)" value="TECO" />
              <el-option label="已结算" value="SETTLED" />
              <el-option label="已删除 (DLFL)" value="DELETED" />
            </el-select>
            <el-input v-model="filters['production-orders']" placeholder="订单号/物料/批次/工作中心" clearable style="width: 185px" class="mr-10" @keyup.enter="resetPageAndFetch" @clear="resetPageAndFetch" />
            <el-button type="primary" @click="resetPageAndFetch">查询</el-button>
            <el-upload :action="'/api/v1/data/production-orders/import'" :show-file-list="false" :before-upload="beforeImport" :on-success="handleImportSuccess" :on-error="handleImportError" class="ml-auto mr-10">
              <el-button type="success" plain>导入</el-button>
            </el-upload>
            <el-button type="info" plain @click="handleExport('production-orders')">导出</el-button>
          </div>
          <el-table :data="tableData['production-orders']" v-loading="loading" border stripe height="calc(100vh - 300px)">
            <el-table-column prop="factory_no" label="工厂" width="70" fixed />
            <el-table-column prop="order_code" label="生产订单号" width="130" fixed />
            <el-table-column prop="workshop_code" label="所属车间" width="108" show-overflow-tooltip>
              <template #default="{ row }">{{ row.workshop_code || '-' }}</template>
            </el-table-column>
            <el-table-column prop="order_type" label="类型" width="75" align="center" />
            <el-table-column prop="material_code" label="物料编码" width="125" show-overflow-tooltip />
            <el-table-column prop="material_desc" label="物料描述" min-width="150" show-overflow-tooltip />
            <el-table-column prop="batch_no" label="批次号" width="110" show-overflow-tooltip />
            <el-table-column label="计划数量" width="115" align="right">
              <template #default="{ row }">
                {{ formatQty(row.target_quantity) }} <span class="text-muted">{{ row.base_unit || '' }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="operation_count" label="工序数" width="72" align="center" />
            <el-table-column prop="work_centers" label="工作中心" width="130" show-overflow-tooltip />
            <el-table-column prop="plan_start_time" label="计划开始" width="110">
              <template #default="{ row }">{{ (row.plan_start_time || '').slice(0, 10) || '-' }}</template>
            </el-table-column>
            <el-table-column prop="plan_end_time" label="计划结束" width="110">
              <template #default="{ row }">{{ (row.plan_end_time || '').slice(0, 10) || '-' }}</template>
            </el-table-column>
            <el-table-column label="订单状态 (SAP生效码)" min-width="195" show-overflow-tooltip>
              <template #default="{ row }">
                <el-tag size="small" :type="getOrderStatusTag(row.status)" effect="plain" style="margin-right: 6px;">
                  {{ getOrderStatusLabel(row.status) }}
                </el-tag>
                <span v-if="row.sap_status_codes" style="font-size: 11.5px; color: #94a3b8;">{{ row.sap_status_codes }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="data_source" label="来源" width="76" align="center">
              <template #default="{ row }">
                <el-tag size="small" :type="row.data_source === 'SAP' ? 'primary' : 'info'" effect="plain">
                  {{ row.data_source === 'SAP' ? 'SAP' : '手工' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="96" align="center" fixed="right">
              <template #default="{ row }">
                <el-button type="primary" link size="small" @click="openOrderDetail(row)">联合详情</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-container">
            <el-pagination v-model:current-page="pages['production-orders']" v-model:page-size="pageSizes['production-orders']" :page-sizes="pageSizeOptions" :total="totals['production-orders']" layout="total, sizes, prev, pager, next, jumper" @size-change="handleSizeChange" @current-change="fetchData" />
          </div>
        </el-tab-pane>

        <!-- 确认报工记录 -->
        <el-tab-pane label="确认报工记录" name="confirmations">
          <div class="filter-bar">
            <el-select v-model="factoryFilters.confirmations" placeholder="全部工厂" clearable style="width: 115px" class="mr-10" @change="resetPageAndFetch">
              <el-option v-for="f in factories" :key="f" :label="f" :value="f" />
            </el-select>
            <el-select v-model="sourceFilters.confirmations" placeholder="全部来源" clearable style="width: 110px" class="mr-10" @change="resetPageAndFetch">
              <el-option label="SAP同步" value="SAP" />
              <el-option label="手工导入" value="MANUAL" />
            </el-select>
            <el-input v-model="filters.confirmations" placeholder="订单号/物料/确认单号/工作中心" clearable style="width: 215px" class="mr-10" @keyup.enter="resetPageAndFetch" @clear="resetPageAndFetch" />
            <el-radio-group v-model="confViewMode" size="small" class="mr-10" @change="resetPageAndFetch">
              <el-radio-button value="merged">按订单+工序合并</el-radio-button>
              <el-radio-button value="raw">SAP原始流水</el-radio-button>
            </el-radio-group>
            <el-checkbox v-if="confViewMode === 'raw'" v-model="confValidOnly" class="mr-10" @change="resetPageAndFetch">仅有效报工</el-checkbox>
            <el-button type="primary" @click="resetPageAndFetch">查询</el-button>
            <el-button type="warning" plain class="mr-10" @click="handleDownloadTemplate(activeTab)">下载导入模板</el-button>
            <el-upload :action="'/api/v1/data/confirmations/import'" :show-file-list="false" :before-upload="beforeImport" :on-success="handleImportSuccess" :on-error="handleImportError" class="ml-auto mr-10">
              <el-button type="success" plain>Excel 导入</el-button>
            </el-upload>
            <el-button type="info" plain @click="handleExport('confirmations')">Excel 导出</el-button>
          </div>
          <el-table :data="tableData.confirmations" v-loading="loading" border stripe height="calc(100vh - 300px)">
            <el-table-column prop="plant" label="工厂" width="75" fixed />
            <el-table-column prop="order_code" label="生产订单号" width="130" fixed />
            <el-table-column prop="operation_activity" label="工序行" width="75" align="center" />
            <el-table-column prop="material_code" label="物料编码" width="125" show-overflow-tooltip />
            <el-table-column prop="process_name" label="工序名称" width="130" show-overflow-tooltip />
            <el-table-column prop="work_center_code" label="工作中心" width="105" />
            <el-table-column label="产量" width="110" align="right">
              <template #default="{ row }">
                {{ formatQty(row.yield_quantity) }} <span class="text-muted">{{ row.confirmation_unit || row.unit || '' }}</span>
              </template>
            </el-table-column>
            <el-table-column label="报废" width="85" align="right">
              <template #default="{ row }">
                <span :style="{ color: Number(row.scrap_quantity) > 0 ? '#f87171' : '' }">{{ formatQty(row.scrap_quantity) }}</span>
              </template>
            </el-table-column>
            <el-table-column label="工时" width="110" align="right">
              <template #default="{ row }">
                {{ formatQty(row.work_hours) }} <span class="text-muted">{{ row.work_hours_unit || '' }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="final_confirmation" label="最终确认" width="82" align="center">
              <template #default="{ row }">
                <el-tag v-if="row.final_confirmation === 'X'" size="small" type="success" effect="plain">最终</el-tag>
                <span v-else>-</span>
              </template>
            </el-table-column>
            <el-table-column label="确认单号 / 计数" width="170" show-overflow-tooltip>
              <template #default="{ row }">
                {{ row.confirmation_no || '-' }}<span v-if="row.counter"> / {{ row.counter }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="posting_date" label="记账日期" width="108" />
            <el-table-column prop="exec_datetime" label="实际执行时间" width="160" />
            <el-table-column prop="employee_name" label="输入者" width="100" show-overflow-tooltip />
            <el-table-column label="状态" width="95" align="center">
              <template #default="{ row }">
                <el-tag v-if="row.reversed_flag === 'Y'" size="small" type="danger" effect="plain">已冲销</el-tag>
                <el-tag v-else-if="row.cancel_flag === 'Y'" size="small" type="warning" effect="plain">取消抵消</el-tag>
                <el-tag v-else size="small" type="success" effect="plain">有效</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="deviation_reason_desc" label="差异原因" width="120" show-overflow-tooltip />
            <el-table-column prop="data_source" label="来源" width="80" align="center">
              <template #default="{ row }">
                <el-tag size="small" :type="row.data_source === 'SAP' ? 'primary' : 'info'" effect="plain">
                  {{ row.data_source === 'SAP' ? 'SAP' : '手工' }}
                </el-tag>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-container">
            <el-pagination v-model:current-page="pages.confirmations" v-model:page-size="pageSizes.confirmations" :page-sizes="pageSizeOptions" :total="totals.confirmations" layout="total, sizes, prev, pager, next, jumper" @size-change="handleSizeChange" @current-change="fetchData" />
          </div>
        </el-tab-pane>

        <!-- 员工档案 -->
        <el-tab-pane label="员工档案" name="employees">
          <div class="filter-bar emp-filter-bar">
            <el-input
              v-model="filters.employees"
              placeholder="工号/姓名"
              clearable
              style="width: 112px"
              @keyup.enter="resetPageAndFetch"
              @clear="resetPageAndFetch"
            />
            <el-select
              v-model="empFilters.status"
              placeholder="在职状态"
              clearable
              style="width: 84px"
              @change="handleEmpStatusChange"
            >
              <el-option v-for="st in empFilterOptions.employment_statuses" :key="st" :label="st" :value="st" />
            </el-select>
            <el-tree-select
              v-model="empFilters.department"
              :data="empFilterOptions.department_tree"
              :props="{ value: 'value', label: 'label', children: 'children' }"
              :filter-node-method="filterDeptNode"
              :render-after-expand="false"
              placeholder="所属部门（树选/模糊）"
              clearable
              filterable
              allow-create
              default-first-option
              check-strictly
              style="width: 175px"
              @change="resetPageAndFetch"
            >
              <template #default="{ data }">
                <span class="dept-tree-node">
                  <span>{{ data.short_label || data.label }}</span>
                  <span v-if="data.count" class="dept-node-count">{{ data.count }}</span>
                </span>
              </template>
            </el-tree-select>
            <el-input
              v-model="empFilters.direct_manager"
              placeholder="直属上级"
              clearable
              style="width: 92px"
              @keyup.enter="resetPageAndFetch"
              @clear="resetPageAndFetch"
            />
            <el-select
              v-model="empFilters.department_head"
              placeholder="部门负责人"
              clearable
              filterable
              allow-create
              default-first-option
              style="width: 112px"
              @change="resetPageAndFetch"
            >
              <el-option
                v-for="dh in empFilterOptions.department_heads"
                :key="dh.id"
                :label="dh.name"
                :value="dh.id"
              >
                <span class="dept-tree-node">
                  <span>{{ dh.name }}</span>
                  <span class="dept-node-count">{{ dh.count }}</span>
                </span>
              </el-option>
            </el-select>
            <el-select
              v-model="empFilters.workshop"
              placeholder="所属车间"
              clearable
              filterable
              style="width: 125px"
              @change="resetPageAndFetch"
            >
              <el-option label="全部正式车间" value="__ALL_PROD__" />
              <el-option label="无车间" value="__NONE__" />
              <el-option v-for="ws in empFilterOptions.workshops" :key="ws" :label="ws" :value="ws" />
            </el-select>
            <el-select
              v-model="empFilters.prod_position"
              placeholder="本系统职位"
              clearable
              style="width: 108px"
              @change="resetPageAndFetch"
            >
              <el-option v-for="p in empFilterOptions.prod_positions" :key="p" :label="p" :value="p" />
            </el-select>
            <el-select
              v-model="empFilters.cost_center"
              placeholder="成本中心"
              clearable
              filterable
              style="width: 120px"
              @change="resetPageAndFetch"
            >
              <el-option v-for="cc in empFilterOptions.cost_centers" :key="cc" :label="cc" :value="cc" />
            </el-select>
            <el-select
              v-model="empFilters.has_leader_auth"
              placeholder="组长权限"
              clearable
              style="width: 96px"
              @change="resetPageAndFetch"
            >
              <el-option label="已开通" value="true" />
              <el-option label="未开通" value="false" />
            </el-select>
            <el-input
              v-model="empFilters.skill"
              placeholder="技能模糊查询"
              clearable
              style="width: 118px"
              @keyup.enter="resetPageAndFetch"
              @clear="resetPageAndFetch"
            />
            <el-select
              v-model="empFilters.health_cert_status"
              placeholder="健康证状态"
              clearable
              style="width: 105px"
              @change="resetPageAndFetch"
            >
              <el-option v-for="st in empFilterOptions.health_cert_statuses" :key="st" :label="st" :value="st" />
            </el-select>
            <el-select
              v-model="empFilters.work_cert_status"
              placeholder="上岗证状态"
              clearable
              style="width: 105px"
              @change="resetPageAndFetch"
            >
              <el-option v-for="st in empFilterOptions.work_cert_statuses" :key="st" :label="st" :value="st" />
            </el-select>
            <el-button type="primary" @click="resetPageAndFetch">查询</el-button>
            <el-button @click="resetEmployeeFilters">重置</el-button>
            <div class="emp-actions ml-auto">
              <el-upload :action="'/api/v1/data/workshop-ledger/import'" :show-file-list="false" :before-upload="beforeImport" :on-success="handleLedgerImportSuccess" :on-error="handleImportError">
                <el-button type="primary" plain>导入车间台账(增量)</el-button>
              </el-upload>
              <el-button type="warning" plain @click="handleDownloadTemplate(activeTab)">导入模板</el-button>
              <el-upload :action="'/api/v1/data/employees/import'" :show-file-list="false" :before-upload="beforeImport" :on-success="handleImportSuccess" :on-error="handleImportError">
                <el-button type="success" plain>导入</el-button>
              </el-upload>
              <el-button type="info" plain @click="handleExport('employees')">导出</el-button>
            </div>
          </div>
          <el-table :data="tableData.employees" v-loading="loading" border stripe height="calc(100vh - 300px)">
            <el-table-column prop="employee_id" label="工号" width="120" fixed />
            <el-table-column prop="name" label="姓名" width="110" fixed />
            <el-table-column prop="status" label="在职状态" width="95" align="center">
              <template #default="scope">
                <el-tag size="small" :type="scope.row.status === '在职' ? 'success' : 'info'">
                  {{ scope.row.status || '在职' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="department_name" label="所属部门" width="170" show-overflow-tooltip />
            <el-table-column prop="direct_manager_name" label="直属上级" width="105" show-overflow-tooltip>
              <template #default="scope">
                <el-tooltip
                  v-if="scope.row.direct_manager_name"
                  :content="`工号: ${scope.row.direct_manager_id || '-'}`"
                  placement="top"
                >
                  <span>{{ scope.row.direct_manager_name }}</span>
                </el-tooltip>
                <span v-else style="color: #909399">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="department_head_name" label="部门负责人" width="110" show-overflow-tooltip>
              <template #default="scope">
                <el-tooltip
                  v-if="scope.row.department_head_name"
                  :content="`负责人工号: ${scope.row.department_head_id || '-'}${scope.row.bu_head_name ? ' | 事业部/分管: ' + scope.row.bu_head_name : ''}`"
                  placement="top"
                >
                  <el-tag size="small" type="warning" effect="plain">{{ scope.row.department_head_name }}</el-tag>
                </el-tooltip>
                <span v-else style="color: #909399">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="prod_position" label="本系统职位" width="105" align="center">
              <template #default="scope">
                <el-tag
                  v-if="scope.row.prod_position"
                  size="small"
                  :type="scope.row.has_leader_auth ? 'warning' : 'info'"
                  effect="plain"
                >
                  {{ scope.row.prod_position }}
                </el-tag>
                <span v-else style="color: #909399">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="has_leader_auth" label="班组长权限" width="95" align="center">
              <template #default="scope">
                <el-tag v-if="scope.row.has_leader_auth" size="small" type="success">已开通</el-tag>
                <span v-else style="color: #909399">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="workshop_code" label="所属车间" width="135">
              <template #default="scope">
                <template v-if="scope.row.workshop_code">
                  <el-tag
                    v-for="ws in String(scope.row.workshop_code).split(',').filter(Boolean)"
                    :key="ws"
                    size="small"
                    type="success"
                    class="mr-5"
                    style="margin-bottom: 2px;"
                  >{{ ws }}</el-tag>
                </template>
                <span v-else style="color: #909399">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="cost_center" label="成本中心" width="118" show-overflow-tooltip>
              <template #default="scope">
                <span>{{ scope.row.cost_center || '-' }}</span>
              </template>
            </el-table-column>
            <el-table-column label="车间汇报线（组长 / 主管 → 经理 → 部门负责人）" min-width="240" show-overflow-tooltip>
              <template #default="scope">
                <template v-if="scope.row.workshop_supervisor_name || scope.row.workshop_manager_name || scope.row.workshop_dept_head_name">
                  <span v-if="scope.row.workshop_direct_leaders && scope.row.workshop_direct_leaders.length" style="color: #606266; margin-right: 6px;">
                    组长:{{ scope.row.workshop_direct_leaders.join('、') }}
                  </span>
                  <el-tag v-if="scope.row.workshop_supervisor_name" size="small" type="info" effect="plain" class="mr-5">主管:{{ scope.row.workshop_supervisor_name }}</el-tag>
                  <el-tag v-if="scope.row.workshop_manager_name" size="small" type="primary" effect="plain" class="mr-5">经理:{{ scope.row.workshop_manager_name }}</el-tag>
                  <el-tag v-if="scope.row.workshop_dept_head_name" size="small" type="warning" effect="plain">负责人:{{ scope.row.workshop_dept_head_name }}</el-tag>
                </template>
                <span v-else style="color: #909399">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="health_cert_status" label="健康证状态" width="110" align="center">
              <template #default="scope">
                <el-tag
                  size="small"
                  :type="scope.row.health_cert_status === '有效' ? 'success' : (scope.row.health_cert_status === '即将过期' ? 'warning' : 'danger')"
                >
                  {{ scope.row.health_cert_status || '无健康证' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="work_cert_status" label="上岗证状态" width="110" align="center">
              <template #default="scope">
                <el-tag size="small" :type="scope.row.work_cert_status === '有效' ? 'success' : (scope.row.work_cert_status === '过期' ? 'danger' : 'info')">
                  {{ scope.row.work_cert_status || '无上岗证' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="skill_details" label="上岗证技能（本系统岗位名称 / 岗位性质）" min-width="320">
              <template #default="scope">
                <template v-if="scope.row.skill_details && scope.row.skill_details.length > 0">
                  <template v-if="groupSkillsByWorkshop(scope.row.skill_details).length <= 1">
                    <el-tag
                      v-for="(sk, idx) in scope.row.skill_details"
                      :key="`${sk.workshop_name}-${sk.position_name}-${idx}`"
                      size="small"
                      :type="sk.position_nature === '关键' ? 'danger' : 'primary'"
                      effect="plain"
                      class="mr-5"
                      style="margin-bottom: 4px;"
                    >
                      {{ sk.position_name }} · {{ sk.position_nature }}
                    </el-tag>
                  </template>
                  <div v-else class="multi-ws-skill-groups">
                    <div
                      v-for="grp in groupSkillsByWorkshop(scope.row.skill_details)"
                      :key="grp.workshop"
                      class="ws-skill-row"
                    >
                      <el-tag size="small" type="success" class="mr-5 ws-group-label">{{ grp.workshop || '未指定车间' }}</el-tag>
                      <el-tag
                        v-for="(sk, idx) in grp.skills"
                        :key="`${grp.workshop}-${sk.position_name}-${idx}`"
                        size="small"
                        :type="sk.position_nature === '关键' ? 'danger' : 'primary'"
                        effect="plain"
                        class="mr-5"
                        style="margin-bottom: 3px;"
                      >
                        {{ sk.position_name }} · {{ sk.position_nature }}
                      </el-tag>
                    </div>
                  </div>
                </template>
                <span v-else style="color: #909399">无技能</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="90" fixed="right" align="center">
              <template #default="scope">
                <el-button type="primary" link size="small" @click="openEmpProdDialog(scope.row)">生产维护</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-container">
            <el-pagination
              v-model:current-page="pages.employees"
              v-model:page-size="pageSizes.employees"
              :page-sizes="pageSizeOptions"
              :total="totals.employees"
              layout="total, sizes, prev, pager, next, jumper"
              @size-change="handleSizeChange"
              @current-change="fetchData"
            />
          </div>
        </el-tab-pane>

        <!-- 出勤排班记录 -->
        <el-tab-pane label="出勤排班记录" name="attendances">
          <div class="filter-bar">
            <el-input v-model="filters.attendances" placeholder="工号" style="width: 200px" class="mr-10" />
            <el-button type="primary" @click="resetPageAndFetch">查询</el-button>
            <el-button type="warning" plain class="mr-10" @click="handleDownloadTemplate(activeTab)">下载导入模板</el-button>
            <el-upload :action="'/api/v1/data/attendances/import'" :show-file-list="false" :before-upload="beforeImport" :on-success="handleImportSuccess" :on-error="handleImportError" class="ml-auto mr-10">
              <el-button type="success" plain>Excel 导入</el-button>
            </el-upload>
            <el-button type="info" plain @click="handleExport('attendances')">Excel 导出</el-button>
          </div>
          <el-table :data="tableData.attendances" v-loading="loading" border stripe height="calc(100vh - 300px)">
            <el-table-column prop="id" label="ID" width="80" fixed />
            <el-table-column prop="attendance_date" label="考勤日期" width="120" fixed />
            <el-table-column prop="employee_id" label="工号" width="120" />
            <el-table-column prop="shift_code" label="排班班次" width="120" />
            <el-table-column prop="is_holiday" label="是否节假日" width="100">
              <template #default="scope">{{ scope.row.is_holiday ? '是' : '否' }}</template>
            </el-table-column>
            <el-table-column prop="actual_punch_in" label="实际签到" width="160" />
            <el-table-column prop="actual_punch_out" label="实际签退" width="160" />
            <el-table-column prop="attendance_status" label="考勤状态" width="120" />
            <el-table-column prop="calculated_overtime" label="核算加班(H)" width="120" />
          </el-table>
          <div class="pagination-container">
            <el-pagination v-model:current-page="pages.attendances" v-model:page-size="pageSizes.attendances" :page-sizes="pageSizeOptions" :total="totals.attendances" layout="total, sizes, prev, pager, next, jumper" @size-change="handleSizeChange" @current-change="fetchData" />
          </div>
        </el-tab-pane>

        <!-- 车间与管理矩阵 -->
        <el-tab-pane label="车间与管理矩阵" name="workshops">
          <div class="filter-bar">
            <el-input
              v-model="filters.workshops"
              placeholder="车间名称/事业部/成本中心/主管/经理"
              clearable
              style="width: 260px"
              class="mr-10"
              @keyup.enter="resetPageAndFetch"
              @clear="resetPageAndFetch"
            />
            <el-button type="primary" @click="resetPageAndFetch">查询</el-button>
            <el-button type="success" plain class="mr-10" @click="openWorkshopDialog(null)">+ 新增车间</el-button>
            <el-button type="warning" plain class="mr-10" @click="openAliasDialog">APHR车间对照表</el-button>
            <el-upload :action="'/api/v1/data/workshop-ledger/import'" :show-file-list="false" :before-upload="beforeImport" :on-success="handleLedgerImportSuccess" :on-error="handleImportError" class="ml-auto mr-10">
              <el-button type="primary" plain>导入车间人员台账(增量)</el-button>
            </el-upload>
            <el-button type="info" plain @click="handleExport('workshops')">Excel 导出</el-button>
          </div>
          <el-table :data="tableData.workshops" v-loading="loading" border stripe height="calc(100vh - 300px)">
            <el-table-column prop="workshop_name" label="正式车间" width="135" fixed />
            <el-table-column prop="headcount" label="在职人数" width="85" align="center">
              <template #default="scope">
                <el-tag size="small" type="success">{{ scope.row.headcount ?? 0 }}人</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="business_units" label="所属事业部 / 生产部" width="210" show-overflow-tooltip>
              <template #default="scope">
                <template v-if="scope.row.business_units">
                  <el-tag
                    v-for="bu in String(scope.row.business_units).split(',').filter(Boolean)"
                    :key="bu"
                    size="small"
                    effect="plain"
                    class="mr-5"
                    style="margin-bottom: 2px;"
                  >{{ bu }}</el-tag>
                </template>
                <span v-else style="color: #909399">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="cost_centers" label="关联成本中心" width="160" show-overflow-tooltip>
              <template #default="scope">{{ scope.row.cost_centers || '-' }}</template>
            </el-table-column>
            <el-table-column label="直接组长（班组长角色，支持多人）" min-width="200">
              <template #default="scope">
                <template v-if="scope.row.direct_leaders && scope.row.direct_leaders.length">
                  <el-tag
                    v-for="dl in scope.row.direct_leaders"
                    :key="dl.employee_id"
                    size="small"
                    type="warning"
                    effect="plain"
                    class="mr-5"
                    style="margin-bottom: 2px;"
                  >{{ dl.name }}</el-tag>
                </template>
                <span v-else style="color: #909399">-</span>
              </template>
            </el-table-column>
            <el-table-column label="L1 直属主管" width="110" align="center">
              <template #default="scope">
                <el-tag v-if="scope.row.supervisor_name" size="small" type="info">{{ scope.row.supervisor_name }}</el-tag>
                <span v-else style="color: #c0c4cc">跳过</span>
              </template>
            </el-table-column>
            <el-table-column label="L2 直属经理" width="110" align="center">
              <template #default="scope">
                <el-tag v-if="scope.row.manager_name" size="small" type="primary">{{ scope.row.manager_name }}</el-tag>
                <span v-else style="color: #c0c4cc">跳过</span>
              </template>
            </el-table-column>
            <el-table-column label="L3 部门负责人" width="115" align="center">
              <template #default="scope">
                <el-tag v-if="scope.row.dept_head_name" size="small" type="danger" effect="plain">{{ scope.row.dept_head_name }}</el-tag>
                <span v-else style="color: #c0c4cc">跳过</span>
              </template>
            </el-table-column>
            <el-table-column label="效率系数" width="90" align="center">
              <template #default="scope">
                <el-tag v-if="scope.row.efficiency_coefficient != null && scope.row.efficiency_coefficient !== ''" size="small" type="success" effect="plain">
                  {{ scope.row.efficiency_coefficient }}
                </el-tag>
                <span v-else style="color: #909399">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="sap_work_center_code" label="SAP工作中心" width="135" show-overflow-tooltip>
              <template #default="scope">
                <span v-if="scope.row.sap_work_center_code" style="color: #38bdf8;">{{ scope.row.sap_work_center_code }}</span>
                <span v-else style="color: #909399">-</span>
              </template>
            </el-table-column>
            <el-table-column label="APHR上岗证车间对照" min-width="180">
              <template #default="scope">
                <template v-if="scope.row.aliases && scope.row.aliases.length">
                  <el-tag
                    v-for="al in scope.row.aliases"
                    :key="al"
                    size="small"
                    type="info"
                    effect="plain"
                    class="mr-5"
                    style="margin-bottom: 2px;"
                  >{{ al }}</el-tag>
                </template>
                <span v-else style="color: #909399">-</span>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="76" align="center">
              <template #default="scope">
                <el-tag size="small" :type="scope.row.is_active === false ? 'danger' : 'success'" effect="plain">
                  {{ scope.row.is_active === false ? '已停用' : '启用' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="136" fixed="right" align="center">
              <template #default="scope">
                <el-button type="primary" link size="small" :disabled="scope.row.can_edit === false" @click="openWorkshopDialog(scope.row)">编辑</el-button>
                <el-button
                  :type="scope.row.is_active === false ? 'success' : 'danger'"
                  link
                  size="small"
                  :disabled="scope.row.can_toggle === false"
                  @click="toggleWorkshopStatus(scope.row)"
                >
                  {{ scope.row.is_active === false ? '启用' : '停用' }}
                </el-button>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-container">
            <el-pagination v-model:current-page="pages.workshops" v-model:page-size="pageSizes.workshops" :page-sizes="pageSizeOptions" :total="totals.workshops" layout="total, sizes, prev, pager, next, jumper" @size-change="handleSizeChange" @current-change="fetchData" />
          </div>
        </el-tab-pane>

        <!-- 本系统职位主数据 -->
        <el-tab-pane label="职位主数据" name="prod-positions">
          <div class="filter-bar">
            <el-button type="primary" @click="fetchData">刷新</el-button>
            <el-button type="success" plain class="mr-10" @click="openPositionDialog(null)">+ 新增职位</el-button>
            <span style="color: #909399; font-size: 12px; margin-left: 8px;">
              说明：本系统生产职位独立管理，不与 APHR 职位职级混淆；班组长权限以人员台账「是否开通权限」为准。
            </span>
          </div>
          <el-table :data="tableData['prod-positions']" v-loading="loading" border stripe height="calc(100vh - 300px)">
            <el-table-column prop="position_code" label="职位编码" width="140" />
            <el-table-column prop="position_name" label="职位名称" width="160" />
            <el-table-column prop="employee_count" label="在职人数" width="100" align="center">
              <template #default="scope">
                <el-tag size="small" type="info">{{ scope.row.employee_count ?? 0 }}人</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="default_role_code" label="参考默认角色" width="150" align="center">
              <template #default="scope">{{ scope.row.default_role_code || '-' }}</template>
            </el-table-column>
            <el-table-column prop="sort_order" label="排序" width="80" align="center" />
            <el-table-column prop="is_active" label="状态" width="90" align="center">
              <template #default="scope">
                <el-tag size="small" :type="scope.row.is_active ? 'success' : 'info'">{{ scope.row.is_active ? '启用' : '停用' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="remark" label="说明" min-width="200" show-overflow-tooltip />
            <el-table-column label="操作" width="140" align="center">
              <template #default="scope">
                <el-button type="primary" link size="small" @click="openPositionDialog(scope.row)">编辑</el-button>
                <el-button type="danger" link size="small" @click="handleDeletePosition(scope.row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <!-- 不良原因档案 -->
        <el-tab-pane label="不良原因档案" name="defect-reasons">
          <div class="filter-bar">
            <el-button type="primary" @click="fetchData">刷新</el-button>
            <el-button type="warning" plain class="mr-10" @click="handleDownloadTemplate(activeTab)">下载导入模板</el-button>
            <el-upload :action="'/api/v1/data/defect-reasons/import'" :show-file-list="false" :before-upload="beforeImport" :on-success="handleImportSuccess" :on-error="handleImportError" class="ml-auto mr-10">
              <el-button type="success" plain>Excel 导入</el-button>
            </el-upload>
            <el-button type="info" plain @click="handleExport('defect-reasons')">Excel 导出</el-button>
          </div>
          <el-table :data="tableData['defect-reasons']" v-loading="loading" border stripe height="calc(100vh - 300px)">
            <el-table-column prop="defect_code" label="本地不良代码" width="150" />
            <el-table-column prop="sap_defect_code" label="SAP不良代码" width="150" />
            <el-table-column prop="defect_name" label="不良名称" width="200" />
            <el-table-column prop="description" label="描述" />
          </el-table>
          <div class="pagination-container">
            <el-pagination v-model:current-page="pages['defect-reasons']" v-model:page-size="pageSizes['defect-reasons']" :page-sizes="pageSizeOptions" :total="totals['defect-reasons']" layout="total, sizes, prev, pager, next, jumper" @size-change="handleSizeChange" @current-change="fetchData" />
          </div>
        </el-tab-pane>

      </el-tabs>
    </el-card>

    <!-- 工艺路线工序流明细弹窗 -->
    <el-dialog v-model="routingDetailVisible" :title="`工艺路线工序明细 - ${currentRoutingTitle}`" width="min(1160px, 92vw)" top="8vh">
      <el-table :data="routingDetails" v-loading="routingDetailLoading" border stripe max-height="68vh" style="width: 100%">
        <el-table-column prop="step_seq" label="序号" width="65" align="center" />
        <el-table-column prop="operation_line" label="工序行" width="80" align="center" />
        <el-table-column prop="process_code" label="关联标准工序编码" width="215" show-overflow-tooltip />
        <el-table-column prop="operation_desc" label="工序描述" min-width="180" show-overflow-tooltip />
        <el-table-column prop="work_center_code" label="工作中心" width="105" align="center" />
        <el-table-column prop="work_center_name" label="工作中心描述" width="150" show-overflow-tooltip />
        <el-table-column prop="standard_time_min" label="标准工时(分)" width="115" align="right" />
        <el-table-column prop="standard_time_sec" label="标准工时(秒)" width="115" align="right" />
      </el-table>
    </el-dialog>

    <!-- 生产订单 360° 联合详情弹窗（工序+状态 / 订单实际BOM组件 / 报工明细 / 订单状态轨迹） -->
    <el-dialog v-model="orderDetailVisible" :title="`生产订单联合详情 - ${orderDetailData?.order?.order_code || ''}`" width="min(1120px, 94vw)" top="6vh" destroy-on-close>
      <div v-loading="orderDetailLoading">
        <div v-if="orderDetailData?.order" style="margin-bottom: 12px; padding: 10px 14px; background: rgba(15,23,42,0.45); border: 1px solid rgba(56,189,248,0.22); border-radius: 6px; font-size: 12.5px; display: flex; flex-wrap: wrap; gap: 10px 22px;">
          <span><b>工厂：</b>{{ orderDetailData.order.factory_no || '-' }}</span>
          <span><b>订单类型：</b>{{ orderDetailData.order.order_type || '-' }}</span>
          <span><b>物料：</b>{{ orderDetailData.order.material_code }} {{ orderDetailData.order.material_desc }}</span>
          <span><b>批次：</b>{{ orderDetailData.order.batch_no || '-' }}</span>
          <span><b>计划产量：</b>{{ formatQty(orderDetailData.order.target_quantity) }} {{ orderDetailData.order.base_unit || '' }}</span>
          <span><b>生效SAP状态：</b>{{ orderDetailData.order.sap_status_codes || '-' }}（{{ orderDetailData.order.sap_status_desc || '-' }}）</span>
        </div>

        <el-tabs v-model="orderDetailTab">
          <el-tab-pane :label="`工序与工序状态 (${orderDetailData?.operations?.length || 0})`" name="ops">
            <el-table :data="orderDetailData?.operations || []" border stripe max-height="420px" size="small">
              <el-table-column prop="operation_line" label="工序行" width="75" align="center" />
              <el-table-column prop="work_center" label="工作中心" width="100" />
              <el-table-column prop="work_center_des" label="工作中心描述" width="120" show-overflow-tooltip />
              <el-table-column prop="operation_des" label="工序描述" min-width="150" show-overflow-tooltip />
              <el-table-column label="工序状态 (SAP生效码)" min-width="175" show-overflow-tooltip>
                <template #default="{ row }">
                  <el-tag size="small" :type="getOrderStatusTag(row.primary_status)" effect="plain" style="margin-right: 5px;">
                    {{ row.primary_status_label || '-' }}
                  </el-tag>
                  <span style="font-size: 11px; color: #94a3b8;">{{ row.active_status_codes || '' }}</span>
                </template>
              </el-table-column>
              <el-table-column label="工序数量" width="90" align="right">
                <template #default="{ row }">{{ formatQty(row.operation_qty) }} {{ row.unit || '' }}</template>
              </el-table-column>
              <el-table-column label="有效报工良品" width="100" align="right">
                <template #default="{ row }"><b style="color:#4ade80;">{{ formatQty(row.confirmed_yield) }}</b></template>
              </el-table-column>
              <el-table-column label="报废" width="75" align="right">
                <template #default="{ row }"><span :style="{ color: row.confirmed_scrap > 0 ? '#f87171' : '' }">{{ formatQty(row.confirmed_scrap) }}</span></template>
              </el-table-column>
              <el-table-column label="报工次数" width="78" align="center" prop="conf_count" />
            </el-table>
          </el-tab-pane>

          <el-tab-pane :label="`订单实际BOM组件 (${orderDetailData?.components?.length || 0})`" name="comps">
            <el-table :data="orderDetailData?.components || []" border stripe max-height="420px" size="small">
              <el-table-column prop="operation" label="投料工序" width="85" align="center" />
              <el-table-column prop="component_line" label="组件行" width="75" align="center" />
              <el-table-column prop="material_no" label="子件物料编码" width="135" show-overflow-tooltip />
              <el-table-column prop="material_desc" label="子件物料描述" min-width="170" show-overflow-tooltip />
              <el-table-column label="需求数量" width="110" align="right">
                <template #default="{ row }">{{ formatQty(row.required_qty) }} {{ row.unit || '' }}</template>
              </el-table-column>
              <el-table-column prop="storage_location" label="发料库位" width="90" align="center" />
              <el-table-column prop="movement_type" label="移动类型" width="82" align="center" />
              <el-table-column label="标识" width="150">
                <template #default="{ row }">
                  <el-tag v-if="row.phantom_item_indicator === 'X'" size="small" type="info" style="margin-right:4px;">虚拟</el-tag>
                  <el-tag v-if="row.backflushing_indicator === 'X'" size="small" type="primary" style="margin-right:4px;">反冲</el-tag>
                  <el-tag v-if="row.final_delivery_indicator === 'X'" size="small" type="success" style="margin-right:4px;">完发</el-tag>
                  <el-tag v-if="row.deletion_indicator === 'X'" size="small" type="danger">已删</el-tag>
                </template>
              </el-table-column>
            </el-table>
          </el-tab-pane>

          <el-tab-pane :label="`报工确认明细 (${orderDetailData?.confirmations?.length || 0})`" name="confs">
            <el-table :data="orderDetailData?.confirmations || []" border stripe max-height="420px" size="small">
              <el-table-column prop="operation_activity" label="工序行" width="75" align="center" />
              <el-table-column prop="process_name" label="工序名称" width="125" show-overflow-tooltip />
              <el-table-column prop="work_center_code" label="工作中心" width="95" />
              <el-table-column label="确认单号/计数" width="160">
                <template #default="{ row }">{{ row.confirmation_no }} / {{ row.counter }}</template>
              </el-table-column>
              <el-table-column label="产量" width="95" align="right">
                <template #default="{ row }">{{ formatQty(row.yield_quantity) }} {{ row.confirmation_unit || '' }}</template>
              </el-table-column>
              <el-table-column label="报废" width="75" align="right">
                <template #default="{ row }">{{ formatQty(row.scrap_quantity) }}</template>
              </el-table-column>
              <el-table-column label="工时" width="95" align="right">
                <template #default="{ row }">{{ formatQty(row.work_hours) }} {{ row.work_hours_unit || '' }}</template>
              </el-table-column>
              <el-table-column prop="exec_datetime" label="执行时间" width="150" />
              <el-table-column label="状态" width="85" align="center">
                <template #default="{ row }">
                  <el-tag v-if="row.reversed_flag === 'Y'" size="small" type="danger">已冲销</el-tag>
                  <el-tag v-else-if="row.cancel_flag === 'Y'" size="small" type="warning">取消抵消</el-tag>
                  <el-tag v-else size="small" type="success">有效</el-tag>
                </template>
              </el-table-column>
            </el-table>
          </el-tab-pane>

          <el-tab-pane :label="`订单SAP状态快照 (${orderDetailData?.order?.status_detail?.length || 0})`" name="status">
            <el-table :data="orderDetailData?.order?.status_detail || []" border stripe max-height="420px" size="small">
              <el-table-column prop="status_number" label="SAP状态编号" width="115" />
              <el-table-column prop="status" label="状态短码" width="100" />
              <el-table-column prop="desc" label="SAP状态描述" min-width="150" />
              <el-table-column label="当前是否生效" width="115" align="center">
                <template #default="{ row }">
                  <el-tag size="small" :type="row.is_active ? 'success' : 'info'">{{ row.is_active ? '当前生效' : '已失效' }}</el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="changed_number" label="最新更改号" width="95" align="center" />
              <el-table-column prop="changed_date" label="修改日期" width="105" />
              <el-table-column prop="changed_time" label="修改时间戳" width="145" />
              <el-table-column prop="changed_user" label="更新人" width="110" />
            </el-table>
          </el-tab-pane>
        </el-tabs>
      </div>
    </el-dialog>

    <!-- 车间管理矩阵编辑弹窗 -->
    <el-dialog v-model="wsDialogVisible" :title="wsForm.isEdit ? `编辑车间管理矩阵 - ${wsForm.workshop_code}` : '新增正式车间'" width="620px" destroy-on-close>
      <el-form :model="wsForm" label-width="115px" size="default">
        <el-form-item label="车间名称/编码" required>
          <el-input v-model="wsForm.workshop_code" :disabled="wsForm.isEdit" placeholder="如：前部导管车间" />
        </el-form-item>
        <el-form-item label="所属事业部">
          <el-input v-model="wsForm.business_units" placeholder="多个事业部用英文逗号分隔，如：球囊导管事业部-生产部,百通-生产部" />
        </el-form-item>
        <el-form-item label="关联成本中心">
          <el-input v-model="wsForm.cost_centers" placeholder="多个成本中心用英文逗号分隔，如：404274G007,4112740001" />
        </el-form-item>
        <el-form-item label="直接组长(多人)">
          <el-input v-model="wsForm.direct_leaders_text" placeholder="多个组长用顿号或逗号分隔，如：王珺、徐慧、何胜男（支持姓名或工号）" />
        </el-form-item>
        <el-form-item label="L1 直属主管">
          <el-input v-model="wsForm.supervisor_name" placeholder="姓名或工号（为空则汇报流程自动跳过）" clearable />
        </el-form-item>
        <el-form-item label="L2 直属经理">
          <el-input v-model="wsForm.manager_name" placeholder="姓名或工号（为空则汇报流程自动跳过）" clearable />
        </el-form-item>
        <el-form-item label="L3 部门负责人">
          <el-input v-model="wsForm.dept_head_name" placeholder="姓名或工号（为空则汇报流程自动跳过）" clearable />
        </el-form-item>
        <el-form-item label="效率系数">
          <el-input
            v-model="wsForm.efficiency_coefficient"
            placeholder="如：后部备件 0.18、中包装车间 0.172（留空暂不计算）"
            clearable
          />
        </el-form-item>
        <el-form-item label="SAP工作中心">
          <el-select
            v-model="wsForm.sap_work_centers"
            multiple
            filterable
            allow-create
            default-first-option
            collapse-tags
            collapse-tags-tooltip
            :max-collapse-tags="5"
            placeholder="选择或输入该车间对应的 SAP 工作中心编码（支持多选）"
            style="width: 100%;"
          >
            <el-option
              v-for="wc in sapWorkCenterOptions"
              :key="wc.work_center"
              :label="`${wc.work_center}（${wc.op_count}道工序）`"
              :value="wc.work_center"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="wsDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="wsSaving" @click="saveWorkshopMatrix">保存并同步角色权限</el-button>
      </template>
    </el-dialog>

    <!-- 物料归属车间与效率系数编辑弹窗 -->
    <el-dialog v-model="matDialogVisible" title="维护物料所属车间与效率系数" width="480px" destroy-on-close>
      <el-form :model="matForm" label-width="105px">
        <el-form-item label="物料编码">
          <el-input :model-value="`${matForm.material_code} (${matForm.factory_no})`" disabled />
        </el-form-item>
        <el-form-item label="物料描述">
          <el-input :model-value="matForm.material_desc" disabled />
        </el-form-item>
        <el-form-item label="所属车间">
          <el-select v-model="matForm.workshop_code" placeholder="选择归属正式车间（物料不跨车间）" clearable filterable style="width: 100%;">
            <el-option v-for="w in empWorkshops" :key="w" :label="w" :value="w" />
          </el-select>
        </el-form-item>
        <el-form-item label="效率系数">
          <el-input v-model="matForm.efficiency_coefficient" placeholder="如：0.172（留空则回退车间系数）" clearable />
        </el-form-item>
        <el-form-item label="多工厂同步">
          <el-checkbox v-model="matForm.sync_all_factories">同步应用到该物料编码下所有工厂记录</el-checkbox>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="matDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="matSaving" @click="saveMaterialAttrs">保存</el-button>
      </template>
    </el-dialog>

    <!-- 外部车间名称对照表弹窗 -->
    <el-dialog v-model="aliasDialogVisible" title="APHR 上岗证 / 外部车间名称对照表" width="760px" destroy-on-close>
      <div class="filter-bar" style="margin-bottom: 12px; gap: 8px;">
        <el-select v-model="aliasForm.external_workshop_name" placeholder="选择或输入APHR外部车间名" filterable allow-create default-first-option style="width: 220px">
          <el-option v-for="c in aphrWorkshopCandidates" :key="c" :label="c" :value="c" />
        </el-select>
        <el-select v-model="aliasForm.workshop_code" placeholder="映射到本系统正式车间" filterable style="width: 180px">
          <el-option v-for="ws in empFilterOptions.workshops" :key="ws" :label="ws" :value="ws" />
        </el-select>
        <el-input v-model="aliasForm.remark" placeholder="备注（可选）" style="width: 170px" />
        <el-button type="primary" @click="addWorkshopAlias">新增对照</el-button>
      </div>
      <el-table :data="aliasList" v-loading="aliasLoading" border stripe max-height="420px" size="small">
        <el-table-column prop="source_system" label="来源系统" width="120" />
        <el-table-column prop="external_workshop_name" label="外部车间名称 (APHR)" width="175" />
        <el-table-column prop="workshop_code" label="映射正式车间" width="150">
          <template #default="{ row }">
            <el-tag size="small" type="success">{{ row.workshop_code }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="remark" label="备注" min-width="150" show-overflow-tooltip />
        <el-table-column label="操作" width="75" align="center">
          <template #default="{ row }">
            <el-button type="danger" link size="small" @click="deleteWorkshopAlias(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-dialog>

    <!-- 本系统职位主数据编辑弹窗 -->
    <el-dialog v-model="posDialogVisible" :title="posForm.isEdit ? '编辑生产职位' : '新增生产职位'" width="480px" destroy-on-close>
      <el-form :model="posForm" label-width="105px">
        <el-form-item label="职位编码">
          <el-input v-model="posForm.position_code" :disabled="posForm.isEdit" placeholder="留空自动生成" />
        </el-form-item>
        <el-form-item label="职位名称" required>
          <el-input v-model="posForm.position_name" placeholder="如：作业员 / 组长 / 负责人 / 物料组长" />
        </el-form-item>
        <el-form-item label="参考默认角色">
          <el-select v-model="posForm.default_role_code" clearable style="width: 100%">
            <el-option label="普通员工 (EMPLOYEE)" value="EMPLOYEE" />
            <el-option label="班组长 (TEAM_LEADER)" value="TEAM_LEADER" />
            <el-option label="车间经理 (WORKSHOP_MANAGER)" value="WORKSHOP_MANAGER" />
          </el-select>
        </el-form-item>
        <el-form-item label="排序号">
          <el-input-number v-model="posForm.sort_order" :min="0" :max="999" />
        </el-form-item>
        <el-form-item label="启用状态">
          <el-switch v-model="posForm.is_active" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="posForm.remark" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="posDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="savePosition">保存</el-button>
      </template>
    </el-dialog>

    <!-- 员工生产属性快速维护弹窗 -->
    <el-dialog v-model="empProdDialogVisible" :title="`维护员工生产信息 - ${empProdForm.name} (${empProdForm.employee_id})`" width="500px" destroy-on-close>
      <el-form :model="empProdForm" label-width="115px">
        <el-form-item label="本系统职位">
          <el-select v-model="empProdForm.prod_position" clearable filterable allow-create style="width: 100%">
            <el-option v-for="p in empFilterOptions.prod_positions" :key="p" :label="p" :value="p" />
          </el-select>
        </el-form-item>
        <el-form-item label="正式所属车间">
          <el-select v-model="empProdForm.workshop_code" clearable filterable style="width: 100%">
            <el-option v-for="ws in empFilterOptions.workshops" :key="ws" :label="ws" :value="ws" />
          </el-select>
        </el-form-item>
        <el-form-item label="生产所属部门">
          <el-input v-model="empProdForm.prod_dept_name" placeholder="如：球囊导管事业部-生产部 / 百通-生产部" />
        </el-form-item>
        <el-form-item label="成本中心">
          <el-input v-model="empProdForm.cost_center" placeholder="如：404274G005" />
        </el-form-item>
        <el-form-item label="开通班组长权限">
          <el-switch v-model="empProdForm.has_leader_auth" active-text="具备班组长角色" inactive-text="否" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="empProdDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="saveEmpProdProfile">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import axios from 'axios'
import { ElMessage, ElMessageBox, ElLoading } from 'element-plus'

const activeTab = ref('materials')
const loading = ref(false)
const factories = ref<string[]>([])

const tabs = [
  'materials', 'processes', 'routings', 'boms', 'material-groups',
  'production-orders', 'confirmations', 'employees', 'workshops', 'prod-positions',
  'defect-reasons', 'attendances'
]

const pageSizeOptions = [10, 20, 50, 100]

const tableData = reactive<Record<string, any[]>>({})
const pages = reactive<Record<string, number>>({})
const pageSizes = reactive<Record<string, number>>({})
const totals = reactive<Record<string, number>>({})
const filters = reactive<Record<string, string>>({})
const factoryFilters = reactive<Record<string, string>>({})
const sourceFilters = reactive<Record<string, string>>({})
const confValidOnly = ref(false)
const poStatusFilter = ref('')

const orderDetailVisible = ref(false)
const orderDetailLoading = ref(false)
const orderDetailTab = ref('ops')
const orderDetailData = ref<any>(null)

const ORDER_STATUS_META: Record<string, { label: string; tag: string }> = {
  CREATED: { label: '已建立', tag: 'info' },
  RELEASED: { label: '已释放', tag: 'primary' },
  MATERIAL_ISSUED: { label: '已发料', tag: 'primary' },
  IN_PROGRESS: { label: '生产中', tag: 'warning' },
  PARTIAL_DLV: { label: '部分交货', tag: 'primary' },
  CONFIRMED: { label: '已确认', tag: 'success' },
  DELIVERED: { label: '已交货', tag: 'success' },
  TECO: { label: '技术性完成', tag: 'success' },
  SETTLED: { label: '已结算', tag: 'info' },
  DELETED: { label: '已删除', tag: 'danger' },
  VARIANCE_CALC: { label: '差异计算', tag: 'info' },
}

const getOrderStatusLabel = (code?: string) => (code && ORDER_STATUS_META[code]?.label) || code || '-'
const getOrderStatusTag = (code?: string) => ((code && ORDER_STATUS_META[code]?.tag) || 'info') as any

const poWorkshopFilter = ref('')
const poDateRange = ref<string[] | null>(null)
const confViewMode = ref<'merged' | 'raw'>('merged')

const openPlmLink = () => {
  window.open('http://plm.microport.com.cn/Windchill/', '_blank', 'noopener,noreferrer')
}

const toggleWorkshopStatus = async (row: any) => {
  const nextActive = row.is_active === false
  const actionLabel = nextActive ? '启用' : '停用'
  try {
    await ElMessageBox.confirm(`确认${actionLabel}车间【${row.workshop_name || row.workshop_code}】吗？`, '车间状态确认', {
      type: nextActive ? 'info' : 'warning',
      confirmButtonText: `确认${actionLabel}`,
      cancelButtonText: '取消',
    })
    await axios.patch(`/api/v1/data/workshops/${encodeURIComponent(row.workshop_code)}/status`, { is_active: nextActive })
    ElMessage.success(`已${actionLabel}车间【${row.workshop_name || row.workshop_code}】`)
    fetchData()
  } catch (e: any) {
    if (e !== 'cancel') {
      ElMessage.error(e?.response?.data?.error || `${actionLabel}失败`)
    }
  }
}

const openOrderDetail = async (row: any) => {
  orderDetailVisible.value = true
  orderDetailTab.value = 'ops'
  orderDetailLoading.value = true
  orderDetailData.value = null
  try {
    const res = await axios.get(`/api/v1/data/production-orders/${encodeURIComponent(row.order_code)}/detail`)
    orderDetailData.value = res.data
  } catch {
    ElMessage.error('获取生产订单联合详情失败')
  } finally {
    orderDetailLoading.value = false
  }
}

const empFilters = reactive({
  status: '在职',
  department: '',
  direct_manager: '',
  department_head: '',
  workshop: '',
  prod_position: '',
  cost_center: '',
  has_leader_auth: '',
  skill: '',
  health_cert_status: '',
  work_cert_status: '',
})

interface DeptTreeNode {
  value: string
  label: string
  short_label?: string
  count?: number
  children?: DeptTreeNode[]
}

interface DeptHeadOption {
  id: string
  name: string
  count: number
}

const empFilterOptions = reactive<{
  workshops: string[]
  prod_positions: string[]
  cost_centers: string[]
  prod_depts: string[]
  department_tree: DeptTreeNode[]
  department_heads: DeptHeadOption[]
  employment_statuses: string[]
  health_cert_statuses: string[]
  work_cert_statuses: string[]
}>({
  workshops: [],
  prod_positions: [],
  cost_centers: [],
  prod_depts: [],
  department_tree: [],
  department_heads: [],
  employment_statuses: ['在职', '离职'],
  health_cert_statuses: ['有效', '即将过期', '过期', '无健康证'],
  work_cert_statuses: ['有效', '过期', '无上岗证'],
})

const deptTreeValues = ref<Set<string>>(new Set())

const collectTreeValues = (nodes: DeptTreeNode[], out: Set<string>) => {
  for (const n of nodes) {
    out.add(n.value)
    if (n.children && n.children.length > 0) {
      collectTreeValues(n.children, out)
    }
  }
}

const filterDeptNode = (value: string, data: DeptTreeNode) => {
  if (!value) return true
  const tokens = value.trim().toLowerCase().split(/\s+/).filter(Boolean)
  const target = `${data.label || ''} ${data.short_label || ''}`.toLowerCase()
  return tokens.every(tk => target.includes(tk))
}

const fetchEmployeeFilterOptions = async () => {
  try {
    const params: Record<string, any> = {}
    if (empFilters.status) params.status = empFilters.status
    const res = await axios.get('/api/v1/data/employees/filter-options', { params })
    empFilterOptions.workshops = res.data.workshops || []
    empFilterOptions.prod_positions = res.data.prod_positions || []
    empFilterOptions.cost_centers = res.data.cost_centers || []
    empFilterOptions.prod_depts = res.data.prod_depts || []
    empFilterOptions.department_tree = res.data.department_tree || []
    empFilterOptions.department_heads = res.data.department_heads || []
    if (Array.isArray(res.data.employment_statuses) && res.data.employment_statuses.length > 0) {
      empFilterOptions.employment_statuses = res.data.employment_statuses
    }
    if (Array.isArray(res.data.health_cert_statuses) && res.data.health_cert_statuses.length > 0) {
      empFilterOptions.health_cert_statuses = res.data.health_cert_statuses
    }
    if (Array.isArray(res.data.work_cert_statuses) && res.data.work_cert_statuses.length > 0) {
      empFilterOptions.work_cert_statuses = res.data.work_cert_statuses
    }
    const vals = new Set<string>()
    collectTreeValues(empFilterOptions.department_tree, vals)
    deptTreeValues.value = vals
  } catch {
    // 保持默认选项
  }
}

tabs.forEach(t => {
  tableData[t] = []
  pages[t] = 1
  pageSizes[t] = 20
  totals[t] = 0
  filters[t] = ''
  factoryFilters[t] = ''
  sourceFilters[t] = ''
})

const routingDetailVisible = ref(false)
const routingDetailLoading = ref(false)
const currentRoutingTitle = ref('')
const routingDetails = ref<any[]>([])

const formatQty = (val: any) => {
  if (val === null || val === undefined) return '-'
  const num = Number(val)
  if (Number.isNaN(num)) return String(val)
  return parseFloat(num.toFixed(6)).toString()
}

const groupSkillsByWorkshop = (details: any[]) => {
  if (!Array.isArray(details) || details.length === 0) return []
  const map = new Map<string, any[]>()
  for (const sk of details) {
    const ws = sk.workshop_name || ''
    if (!map.has(ws)) map.set(ws, [])
    map.get(ws)!.push(sk)
  }
  return Array.from(map.entries()).map(([workshop, skills]) => ({ workshop, skills }))
}

const fetchFactories = async () => {
  try {
    const res = await axios.get('/api/v1/data/factories')
    factories.value = res.data.factories || []
  } catch {
    factories.value = ['4040', '4041', '4042', '4043', '4046', '4047', '4048', '4110']
  }
}

const buildEmployeeFilterParams = () => {
  const p: Record<string, any> = {}
  if (filters.employees?.trim()) p.keyword = filters.employees.trim()
  if (empFilters.status) p.status = empFilters.status
  if (empFilters.direct_manager?.trim()) p.direct_manager = empFilters.direct_manager.trim()
  if (empFilters.department_head?.trim()) p.department_head = empFilters.department_head.trim()
  if (empFilters.workshop) p.workshop = empFilters.workshop
  if (empFilters.prod_position) p.prod_position = empFilters.prod_position
  if (empFilters.cost_center) p.cost_center = empFilters.cost_center
  if (empFilters.has_leader_auth) p.has_leader_auth = empFilters.has_leader_auth
  if (empFilters.skill?.trim()) p.skill = empFilters.skill.trim()
  if (empFilters.department?.trim()) {
    const dept = empFilters.department.trim()
    p.department = dept
    p.department_mode = deptTreeValues.value.has(dept) ? 'tree' : 'fuzzy'
  }
  if (empFilters.health_cert_status) p.health_cert_status = empFilters.health_cert_status
  if (empFilters.work_cert_status) p.work_cert_status = empFilters.work_cert_status
  return p
}

const fetchData = async () => {
  loading.value = true
  const tab = activeTab.value
  try {
    const params: Record<string, any> = {
      page: pages[tab],
      size: pageSizes[tab] || 20,
      keyword: filters[tab] || ''
    }
    if (factoryFilters[tab]) params.factory_no = factoryFilters[tab]
    if (sourceFilters[tab]) params.data_source = sourceFilters[tab]
    if (tab === 'materials' && materialWorkshopFilter.value) {
      params.workshop_code = materialWorkshopFilter.value
    }
    if (tab === 'confirmations') {
      params.view_mode = confViewMode.value
      if (confValidOnly.value) params.valid_only = 'true'
    }
    if (tab === 'production-orders') {
      if (poStatusFilter.value) params.status = poStatusFilter.value
      if (poWorkshopFilter.value) params.workshop_code = poWorkshopFilter.value
      if (Array.isArray(poDateRange.value) && poDateRange.value.length === 2) {
        params.start_date = poDateRange.value[0]
        params.end_date = poDateRange.value[1]
      }
    }
    if (tab === 'employees') {
      Object.assign(params, buildEmployeeFilterParams())
    }

    const res = await axios.get('/api/v1/data/' + tab, { params })
    tableData[tab] = res.data.records
    totals[tab] = res.data.total
  } catch (error) {
    ElMessage.error('拉取数据失败')
  } finally {
    loading.value = false
  }
}

const resetPageAndFetch = () => {
  pages[activeTab.value] = 1
  fetchData()
}

const handleSizeChange = () => {
  pages[activeTab.value] = 1
  fetchData()
}

const handleEmpStatusChange = () => {
  fetchEmployeeFilterOptions()
  resetPageAndFetch()
}

const resetEmployeeFilters = () => {
  filters.employees = ''
  empFilters.status = '在职'
  empFilters.department = ''
  empFilters.direct_manager = ''
  empFilters.department_head = ''
  empFilters.workshop = ''
  empFilters.prod_position = ''
  empFilters.cost_center = ''
  empFilters.has_leader_auth = ''
  empFilters.skill = ''
  empFilters.health_cert_status = ''
  empFilters.work_cert_status = ''
  pages.employees = 1
  fetchEmployeeFilterOptions()
  fetchData()
}

const handleTabChange = () => {
  if (activeTab.value === 'employees' && empFilterOptions.department_tree.length === 0) {
    fetchEmployeeFilterOptions()
  }
  fetchData()
}

const openRoutingDetail = async (row: any) => {
  currentRoutingTitle.value = `${row.routing_code} (来源订单: ${row.source_order_no || '-'})`
  routingDetailVisible.value = true
  routingDetailLoading.value = true
  routingDetails.value = []
  try {
    const res = await axios.get(`/api/v1/data/routings/${encodeURIComponent(row.routing_code)}/details`)
    routingDetails.value = res.data.records || []
  } catch {
    ElMessage.error('获取工艺路线明细失败')
  } finally {
    routingDetailLoading.value = false
  }
}

const handleDownloadTemplate = (tab: string) => {
  window.open('/api/v1/data/' + tab + '/export?template=1')
}

const handleExport = (tab: string) => {
  if (tab === 'employees') {
    const qs = new URLSearchParams(buildEmployeeFilterParams()).toString()
    window.open('/api/v1/data/employees/export' + (qs ? `?${qs}` : ''))
    return
  }
  const fac = factoryFilters[tab]
  const qs = fac ? `?factory_no=${encodeURIComponent(fac)}` : ''
  window.open('/api/v1/data/' + tab + '/export' + qs)
}

let importLoadingInstance: any = null

const beforeImport = () => {
  importLoadingInstance = ElLoading.service({
    lock: true,
    text: '正在读取文档并极速导入中，请勿进行其他操作...',
    background: 'rgba(0, 0, 0, 0.7)',
  })
  return true
}

const handleImportSuccess = (res: any) => {
  if (importLoadingInstance) {
    importLoadingInstance.close()
  }
  if (res.error) {
    ElMessage.error(res.error)
  } else {
    ElMessageBox.alert(
      `文档读取总数: ${res.total_read || 0}<br/>` +
      `成功导入数: <span style="color: green">${res.success || 0}</span><br/>` +
      `失败数量: <span style="color: red">${res.fail || 0}</span>` +
      (res.errors && res.errors.length > 0 ? `<br/><br/><span style="color: gray; font-size: 12px">错误详情 (部分): ${res.errors[0]}</span>` : ''),
      '导入结果详细报告',
      {
        dangerouslyUseHTMLString: true,
        type: res.fail > 0 ? 'warning' : 'success'
      }
    ).then(() => {
      if (activeTab.value === 'employees') fetchEmployeeFilterOptions()
      fetchData()
    }).catch(() => {
      if (activeTab.value === 'employees') fetchEmployeeFilterOptions()
      fetchData()
    })
  }
}

const handleImportError = (err: any) => {
  if (importLoadingInstance) {
    importLoadingInstance.close()
  }
  let errorMsg = '网络或服务器异常，导入失败'
  try {
    if (err && err.message) {
      const parsed = JSON.parse(err.message)
      if (parsed.error) errorMsg = parsed.error
    }
  } catch (e) {
    if (typeof err === 'string') errorMsg = err
  }
  ElMessageBox.alert(errorMsg, '导入失败提示', {
    type: 'error',
    confirmButtonText: '确定'
  })
}

// ========== 车间管理矩阵 / 对照表 / 职位主数据 / 员工生产信息维护 ==========
const handleLedgerImportSuccess = (res: any) => {
  if (importLoadingInstance) importLoadingInstance.close()
  if (res.error) {
    ElMessage.error(res.error)
    return
  }
  const corrHtml = (res.corrected_employees || []).length > 0
    ? `<br/><br/><b>工号自动纠偏 (${res.corrected_employees.length}条):</b><br/>` +
      res.corrected_employees.map((c: any) => `${c.name}: ${c.excel_employee_id} → ${c.matched_employee_id}`).join('<br/>')
    : ''
  ElMessageBox.alert(
    `读取人员总数: ${res.total_rows || 0}<br/>` +
    `更新/新增员工: ${res.employees_updated || 0} / ${res.employees_created || 0}<br/>` +
    `同步正式车间: ${res.workshops_upserted || 0} 个，管理矩阵授权: ${res.matrix_rows_written || 0} 条<br/>` +
    `同步登录账号角色: ${(res.user_role_sync?.users_updated || 0) + (res.user_role_sync?.users_created || 0)} 个` +
    corrHtml,
    '车间人员台账导入成功',
    { dangerouslyUseHTMLString: true, type: 'success' }
  ).finally(() => {
    fetchEmployeeFilterOptions()
    fetchData()
  })
}

const wsDialogVisible = ref(false)
const materialWorkshopFilter = ref('')
const matDialogVisible = ref(false)
const matSaving = ref(false)
const matForm = reactive({
  factory_no: '',
  material_code: '',
  material_desc: '',
  workshop_code: '',
  efficiency_coefficient: '',
  sync_all_factories: true,
})
const openMaterialEditDialog = (row: any) => {
  matForm.factory_no = row.factory_no || ''
  matForm.material_code = row.material_code || ''
  matForm.material_desc = row.material_desc || ''
  matForm.workshop_code = row.workshop_code || ''
  matForm.efficiency_coefficient = row.efficiency_coefficient != null ? String(row.efficiency_coefficient) : ''
  matForm.sync_all_factories = true
  matDialogVisible.value = true
}
const saveMaterialAttrs = async () => {
  matSaving.value = true
  try {
    await axios.put(
      `/api/v1/data/materials/${encodeURIComponent(matForm.factory_no)}/${encodeURIComponent(matForm.material_code)}`,
      {
        workshop_code: matForm.workshop_code || '',
        efficiency_coefficient: matForm.efficiency_coefficient.trim() === '' ? null : Number(matForm.efficiency_coefficient.trim()),
        sync_all_factories: matForm.sync_all_factories,
      }
    )
    ElMessage.success('物料所属车间与效率系数已保存')
    matDialogVisible.value = false
    fetchData()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '保存失败')
  } finally {
    matSaving.value = false
  }
}

const wsSaving = ref(false)
const sapWorkCenterOptions = ref<Array<{ work_center: string; op_count: number }>>([])
const loadSapWorkCenterOptions = async () => {
  if (sapWorkCenterOptions.value.length > 0) return
  try {
    const res = await axios.get('/api/v1/report/production/options')
    sapWorkCenterOptions.value = res.data.sap_work_centers || []
  } catch {
    sapWorkCenterOptions.value = []
  }
}
const wsForm = reactive({
  isEdit: false,
  workshop_code: '',
  business_units: '',
  cost_centers: '',
  direct_leaders_text: '',
  supervisor_name: '',
  manager_name: '',
  dept_head_name: '',
  efficiency_coefficient: '',
  sap_work_center_code: '',
  sap_work_centers: [] as string[],
})

const openWorkshopDialog = (row: any) => {
  loadSapWorkCenterOptions()
  if (row) {
    wsForm.isEdit = true
    wsForm.workshop_code = row.workshop_code || ''
    wsForm.business_units = row.business_units || ''
    wsForm.cost_centers = row.cost_centers || ''
    wsForm.direct_leaders_text = (row.direct_leaders || []).map((d: any) => d.name).join('、')
    wsForm.supervisor_name = row.supervisor_name || ''
    wsForm.manager_name = row.manager_name || ''
    wsForm.dept_head_name = row.dept_head_name || ''
    wsForm.efficiency_coefficient = row.efficiency_coefficient != null ? String(row.efficiency_coefficient) : ''
    wsForm.sap_work_center_code = row.sap_work_center_code || ''
    wsForm.sap_work_centers = (row.sap_work_center_code || '')
      .split(/[,，;；\s]+/)
      .map((s: string) => s.trim())
      .filter(Boolean)
  } else {
    wsForm.isEdit = false
    wsForm.workshop_code = ''
    wsForm.business_units = ''
    wsForm.cost_centers = ''
    wsForm.direct_leaders_text = ''
    wsForm.supervisor_name = ''
    wsForm.manager_name = ''
    wsForm.dept_head_name = ''
    wsForm.efficiency_coefficient = ''
    wsForm.sap_work_center_code = ''
    wsForm.sap_work_centers = []
  }
  wsDialogVisible.value = true
}

const saveWorkshopMatrix = async () => {
  if (!wsForm.workshop_code.trim()) {
    ElMessage.warning('请填写车间名称/编码')
    return
  }
  wsSaving.value = true
  try {
    const leaders = wsForm.direct_leaders_text
      .split(/[、/,，;；\s]+/)
      .map(s => s.trim())
      .filter(Boolean)
    const payload = {
      workshop_code: wsForm.workshop_code.trim(),
      workshop_name: wsForm.workshop_code.trim(),
      business_units: wsForm.business_units.trim(),
      cost_centers: wsForm.cost_centers.trim(),
      direct_leaders: leaders,
      supervisor_name: wsForm.supervisor_name.trim(),
      manager_name: wsForm.manager_name.trim(),
      dept_head_name: wsForm.dept_head_name.trim(),
      efficiency_coefficient: wsForm.efficiency_coefficient.trim() === '' ? null : Number(wsForm.efficiency_coefficient.trim()),
      sap_work_center_code: wsForm.sap_work_centers.map(s => s.trim().toUpperCase()).filter(Boolean).join(','),
    }
    if (wsForm.isEdit) {
      await axios.put(`/api/v1/data/workshops/${encodeURIComponent(wsForm.workshop_code.trim())}`, payload)
    } else {
      await axios.post('/api/v1/data/workshops', payload)
    }
    ElMessage.success('车间管理矩阵已保存并同步系统角色权限')
    wsDialogVisible.value = false
    fetchEmployeeFilterOptions()
    fetchData()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '保存失败')
  } finally {
    wsSaving.value = false
  }
}

const aliasDialogVisible = ref(false)
const aliasLoading = ref(false)
const aliasList = ref<any[]>([])
const aphrWorkshopCandidates = ref<string[]>([])
const aliasForm = reactive({
  source_system: 'APHR_PERMIT',
  external_workshop_name: '',
  workshop_code: '',
  remark: '',
})

const fetchWorkshopAliases = async () => {
  aliasLoading.value = true
  try {
    const res = await axios.get('/api/v1/data/workshop-aliases')
    aliasList.value = res.data.records || []
    aphrWorkshopCandidates.value = res.data.aphr_workshop_candidates || []
  } catch {
    ElMessage.error('加载车间对照表失败')
  } finally {
    aliasLoading.value = false
  }
}

const openAliasDialog = () => {
  aliasDialogVisible.value = true
  fetchWorkshopAliases()
}

const addWorkshopAlias = async () => {
  if (!aliasForm.external_workshop_name || !aliasForm.workshop_code) {
    ElMessage.warning('请选择外部车间名称与映射的正式车间')
    return
  }
  try {
    await axios.post('/api/v1/data/workshop-aliases', { ...aliasForm })
    ElMessage.success('对照关系已添加')
    aliasForm.external_workshop_name = ''
    aliasForm.remark = ''
    fetchWorkshopAliases()
    fetchData()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '添加失败')
  }
}

const deleteWorkshopAlias = async (row: any) => {
  try {
    await axios.delete(`/api/v1/data/workshop-aliases/${row.id}`)
    ElMessage.success('已删除对照关系')
    fetchWorkshopAliases()
    fetchData()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '删除失败')
  }
}

const posDialogVisible = ref(false)
const posForm = reactive({
  isEdit: false,
  position_code: '',
  position_name: '',
  default_role_code: 'EMPLOYEE',
  sort_order: 50,
  is_active: true,
  remark: '',
})

const openPositionDialog = (row: any) => {
  if (row) {
    posForm.isEdit = true
    posForm.position_code = row.position_code || ''
    posForm.position_name = row.position_name || ''
    posForm.default_role_code = row.default_role_code || ''
    posForm.sort_order = row.sort_order ?? 0
    posForm.is_active = row.is_active !== false
    posForm.remark = row.remark || ''
  } else {
    posForm.isEdit = false
    posForm.position_code = ''
    posForm.position_name = ''
    posForm.default_role_code = 'EMPLOYEE'
    posForm.sort_order = 50
    posForm.is_active = true
    posForm.remark = ''
  }
  posDialogVisible.value = true
}

const savePosition = async () => {
  if (!posForm.position_name.trim()) {
    ElMessage.warning('请输入职位名称')
    return
  }
  try {
    const payload = {
      position_code: posForm.position_code.trim(),
      position_name: posForm.position_name.trim(),
      default_role_code: posForm.default_role_code || '',
      sort_order: posForm.sort_order,
      is_active: posForm.is_active,
      remark: posForm.remark.trim(),
    }
    if (posForm.isEdit) {
      await axios.put(`/api/v1/data/prod-positions/${encodeURIComponent(posForm.position_code)}`, payload)
    } else {
      await axios.post('/api/v1/data/prod-positions', payload)
    }
    ElMessage.success('职位主数据已保存')
    posDialogVisible.value = false
    fetchEmployeeFilterOptions()
    fetchData()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '保存失败')
  }
}

const handleDeletePosition = async (row: any) => {
  try {
    await ElMessageBox.confirm(`确认删除职位【${row.position_name}】吗？`, '提示', { type: 'warning' })
    await axios.delete(`/api/v1/data/prod-positions/${encodeURIComponent(row.position_code)}`)
    ElMessage.success('已删除')
    fetchEmployeeFilterOptions()
    fetchData()
  } catch (e: any) {
    if (e !== 'cancel') {
      ElMessage.error(e?.response?.data?.error || '删除失败')
    }
  }
}

const empProdDialogVisible = ref(false)
const empProdForm = reactive({
  employee_id: '',
  name: '',
  prod_position: '',
  workshop_code: '',
  prod_dept_name: '',
  cost_center: '',
  has_leader_auth: false,
})

const openEmpProdDialog = (row: any) => {
  empProdForm.employee_id = row.employee_id || ''
  empProdForm.name = row.name || ''
  empProdForm.prod_position = row.prod_position || ''
  empProdForm.workshop_code = row.workshop_code || ''
  empProdForm.prod_dept_name = row.prod_dept_name || row.department_name || ''
  empProdForm.cost_center = row.cost_center || ''
  empProdForm.has_leader_auth = Boolean(row.has_leader_auth)
  empProdDialogVisible.value = true
}

const saveEmpProdProfile = async () => {
  try {
    await axios.put(`/api/v1/data/employees/${encodeURIComponent(empProdForm.employee_id)}/prod-profile`, {
      prod_position: empProdForm.prod_position,
      workshop_code: empProdForm.workshop_code,
      prod_dept_name: empProdForm.prod_dept_name,
      cost_center: empProdForm.cost_center,
      has_leader_auth: empProdForm.has_leader_auth,
    })
    ElMessage.success('员工生产信息已更新')
    empProdDialogVisible.value = false
    fetchEmployeeFilterOptions()
    fetchData()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '保存失败')
  }
}

onMounted(() => {
  fetchFactories()
  fetchEmployeeFilterOptions()
  fetchData()
})
</script>

<style scoped>
.data-container {
  height: 100%;
}
.data-card {
  height: 100%;
}
.filter-bar {
  margin-bottom: 16px;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 0;
}
.emp-filter-bar {
  flex-wrap: nowrap;
  gap: 6px;
  overflow-x: auto;
  padding-bottom: 2px;
}
.emp-filter-bar > * {
  flex-shrink: 0;
}
.emp-filter-bar .el-button {
  padding-left: 10px;
  padding-right: 10px;
}
.emp-filter-bar .el-button + .el-button {
  margin-left: 0;
}
.emp-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}
.dept-tree-node {
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding-right: 8px;
  gap: 8px;
}
.dept-node-count {
  font-size: 11px;
  color: #909399;
}
.mr-5 { margin-right: 5px; }
.mr-10 { margin-right: 10px; }
.ml-auto { margin-left: auto; }
.multi-ws-skill-groups {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.ws-skill-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
}
.ws-group-label {
  font-weight: 600;
  margin-bottom: 3px;
}
.pagination-container {
  margin-top: 20px;
  display: flex;
  justify-content: flex-end;
}
:deep(.el-card__body) {
  height: 100%;
  display: flex;
  flex-direction: column;
}
:deep(.el-tabs) {
  flex: 1;
  display: flex;
  flex-direction: column;
}
:deep(.el-tabs__content) {
  flex: 1;
  overflow: auto;
}
</style>
