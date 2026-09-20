<script setup lang="ts">
import { ref, watch, computed } from 'vue'
import { Warning } from '@element-plus/icons-vue'
import { useToolStore } from '@/stores/tool'
import { useKnowledgeStore } from '@/stores/knowledge'
import { useWorkflowListStore } from '@/stores/workflow'
import { useMcpStore } from '@/stores/mcp'
import { useSkillStore } from '@/stores/skill'

interface Props {
  tools: string[]
  kbs: string[]
  wfs: string[]
  mcps: string[]
  skills: string[]
  readonly?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  readonly: false
})

const emit = defineEmits<{
  update: [capabilities: {
    tools: string[]
    kbs: string[]
    wfs: string[]
    mcps: string[]
    skills: string[]
  }]
}>()

const toolStore = useToolStore()
const knowledgeStore = useKnowledgeStore()
const workflowListStore = useWorkflowListStore()
const mcpStore = useMcpStore()
const skillStore = useSkillStore()

const selectedTools = ref<string[]>([])
const selectedKbs = ref<string[]>([])
const selectedWfs = ref<string[]>([])
const selectedMcps = ref<string[]>([])
const selectedSkills = ref<string[]>([])

// 当前激活的 Tab
const activeTab = ref('tools')

// 从 store 获取 loading 状态
const loading = computed(() => ({
  tools: toolStore.loading,
  kbs: knowledgeStore.loading,
  wfs: workflowListStore.loading,
  mcps: mcpStore.loading,
  skills: skillStore.loading
}))

// 错误状态（保留用于 UI 显示）
const error = ref({
  tools: null as string | null,
  kbs: null as string | null,
  wfs: null as string | null,
  mcps: null as string | null,
  skills: null as string | null
})

// 获取工具候选列表
const toolOptions = computed(() => {
  return toolStore.tools.map(t => ({
    label: t.name,
    value: t.id
  }))
})

// 获取知识库候选列表
const kbOptions = computed(() => {
  return knowledgeStore.kbList.map(kb => ({
    label: `${kb.name} (${kb.docCount || 0} 个文档)`,
    value: kb.id
  }))
})

// 获取工作流候选列表
const workflowOptions = computed(() => {
  return workflowListStore.workflows.map(w => ({
    label: w.name,
    value: w.id
  }))
})

// 获取 MCP 候选列表
const mcpOptions = computed(() => {
  return mcpStore.mcps.map(m => ({
    label: `${m.name} (${m.tp})`,
    value: m.id
  }))
})

// 获取技能候选列表
const skillOptions = computed(() => {
  return skillStore.skills.map(s => ({
    label: `${s.ico} ${s.name}`,
    value: s.id
  }))
})

// 初始化标记，避免初始化时触发 emit
const isInitialized = ref(false)

// 监听 props 变化
watch(() => [props.tools, props.kbs, props.wfs, props.mcps, props.skills], ([tools, kbs, wfs, mcps, skills]) => {
  // 每次props变化都更新本地状态（包括编辑不同智能体时）
  selectedTools.value = [...(tools || [])]
  selectedKbs.value = [...(kbs || [])]
  selectedWfs.value = [...(wfs || [])]
  selectedMcps.value = [...(mcps || [])]
  selectedSkills.value = [...(skills || [])]

  // 标记已初始化
  if (!isInitialized.value) {
    isInitialized.value = true
  }
}, { immediate: true })

// 监听选择变化（用户操作时触发）
watch([selectedTools, selectedKbs, selectedWfs, selectedMcps, selectedSkills], ([tools, kbs, wfs, mcps, skills]) => {
  // 只有初始化完成后才 emit，避免死循环
  if (isInitialized.value) {
    emit('update', {
      tools: tools || [],
      kbs: kbs || [],
      wfs: wfs || [],
      mcps: mcps || [],
      skills: skills || []
    })
  }
}, { deep: true })

// 注意：数据加载由父组件 AgentConfigDrawer.loadCandidateData() 负责
// 这里不需要重复加载，避免数据被清空或覆盖

// 计算总挂载数
const totalCount = computed(() => {
  return selectedTools.value.length + selectedKbs.value.length +
         selectedWfs.value.length + selectedMcps.value.length +
         selectedSkills.value.length
})
</script>

<template>
  <div class="capability-picker">
    <el-tabs v-model="activeTab">
      <!-- 工具 Tab -->
      <el-tab-pane label="工具" name="tools">
        <div class="tab-content">
          <el-select
            v-model="selectedTools"
            multiple
            placeholder="选择要挂载的工具"
            :disabled="readonly"
            :loading="loading.tools"
            style="width: 100%"
          >
            <el-option
              v-for="option in toolOptions"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </el-select>
          <div class="selection-hint">
            <span v-if="error.tools" class="error-text">
              <el-icon><Warning /></el-icon> {{ error.tools }}
            </span>
            <span v-else-if="loading.tools">加载中...</span>
            <span v-else>已选择 {{ selectedTools.length }} 个工具</span>
          </div>
        </div>
      </el-tab-pane>

      <!-- 知识库 Tab -->
      <el-tab-pane label="知识库" name="kbs">
        <div class="tab-content">
          <el-select
            v-model="selectedKbs"
            multiple
            placeholder="选择要挂载的知识库"
            :disabled="readonly"
            :loading="loading.kbs"
            style="width: 100%"
          >
            <el-option
              v-for="option in kbOptions"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </el-select>
          <div class="selection-hint">
            <span v-if="error.kbs" class="error-text">
              <el-icon><Warning /></el-icon> {{ error.kbs }}
            </span>
            <span v-else-if="loading.kbs">加载中...</span>
            <span v-else>已选择 {{ selectedKbs.length }} 个知识库</span>
          </div>
        </div>
      </el-tab-pane>

      <!-- 工作流 Tab -->
      <el-tab-pane label="工作流" name="wfs">
        <div class="tab-content">
          <el-select
            v-model="selectedWfs"
            multiple
            placeholder="选择要挂载的工作流"
            :disabled="readonly"
            :loading="loading.wfs"
            style="width: 100%"
          >
            <el-option
              v-for="option in workflowOptions"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </el-select>
          <div class="selection-hint">
            <span v-if="error.wfs" class="error-text">
              <el-icon><Warning /></el-icon> {{ error.wfs }}
            </span>
            <span v-else-if="loading.wfs">加载中...</span>
            <span v-else>已选择 {{ selectedWfs.length }} 个工作流</span>
          </div>
        </div>
      </el-tab-pane>

      <!-- MCP Tab -->
      <el-tab-pane label="MCP" name="mcps">
        <div class="tab-content">
          <el-select
            v-model="selectedMcps"
            multiple
            placeholder="选择要挂载的 MCP 服务"
            :disabled="readonly"
            :loading="loading.mcps"
            style="width: 100%"
          >
            <el-option
              v-for="option in mcpOptions"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </el-select>
          <div class="selection-hint">
            <span v-if="error.mcps" class="error-text">
              <el-icon><Warning /></el-icon> {{ error.mcps }}
            </span>
            <span v-else-if="loading.mcps">加载中...</span>
            <span v-else>已选择 {{ selectedMcps.length }} 个 MCP 服务</span>
          </div>
        </div>
      </el-tab-pane>

      <!-- 技能 Tab -->
      <el-tab-pane label="技能" name="skills">
        <div class="tab-content">
          <el-select
            v-model="selectedSkills"
            multiple
            placeholder="选择要挂载的技能"
            :disabled="readonly"
            :loading="loading.skills"
            style="width: 100%"
          >
            <el-option
              v-for="option in skillOptions"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </el-select>
          <div class="selection-hint">
            <span v-if="error.skills" class="error-text">
              <el-icon><Warning /></el-icon> {{ error.skills }}
            </span>
            <span v-else-if="loading.skills">加载中...</span>
            <span v-else>已选择 {{ selectedSkills.length }} 个技能</span>
          </div>
        </div>
      </el-tab-pane>
    </el-tabs>

    <div class="summary">
      <el-alert
        type="info"
        :closable="false"
        show-icon
      >
        <template #title>
          总计挂载：{{ totalCount }} 个资源
        </template>
      </el-alert>
    </div>
  </div>
</template>

<style lang="scss" scoped>
.capability-picker {
  padding: 16px;
  background: #f9fafb;
  border-radius: 4px;
}

.tab-content {
  padding: 16px 0;
}

.selection-hint {
  margin-top: 8px;
  font-size: 12px;
  color: #909399;
  display: flex;
  align-items: center;
  gap: 4px;
}

.error-text {
  color: #f56c6c;
  display: flex;
  align-items: center;
  gap: 4px;
}

.summary {
  margin-top: 16px;
}
</style>