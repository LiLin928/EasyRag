<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import type { ChunkAsset } from '@/types/knowledge'

interface Props {
  visible: boolean
  chunk: ChunkAsset | null
  saving: boolean
}

interface Emits {
  (e: 'update:visible', value: boolean): void
  (e: 'save', chunkId: string, content: string, metadata?: Record<string, unknown>): void
}

const props = defineProps<Props>()
const emit = defineEmits<Emits>()

const content = ref('')
const metadata = ref<Record<string, unknown>>({})
const contentLength = computed(() => content.value.length)
const hasChanges = computed(() => {
  if (!props.chunk) return false
  const contentChanged = content.value !== props.chunk.content
  const metadataChanged = JSON.stringify(metadata.value) !== JSON.stringify(props.chunk.metadata || {})
  return contentChanged || metadataChanged
})

watch(
  () => props.visible,
  (visible) => {
    if (visible && props.chunk) {
      content.value = props.chunk.content
      metadata.value = { ...props.chunk.metadata }
    }
  }
)

function handleClose(): void {
  if (hasChanges.value) {
    // 显示确认对话框
    if (!confirm('有未保存的更改，确定要关闭吗？')) {
      return
    }
  }
  emit('update:visible', false)
}

function handleSave(): void {
  if (!props.chunk) return
  if (!content.value.trim()) {
    ElMessage.warning('分段内容不能为空')
    return
  }
  emit('save', props.chunk.id, content.value, metadata.value)
}
</script>

<template>
  <el-drawer
    :model-value="visible"
    title="编辑分段内容"
    size="min(640px, 96vw)"
    class="content-editor-drawer"
    @update:model-value="emit('update:visible', $event)"
    @close="handleClose"
  >
    <div v-if="chunk" class="editor-body">
      <div class="editor-header">
        <div class="chunk-info">
          <el-tag size="small" type="info">{{ chunk.document_name }}</el-tag>
          <el-tag v-if="chunk.section_path" size="small">{{ chunk.section_path }}</el-tag>
        </div>
        <div class="content-stats">
          <span class="char-count">{{ contentLength }} 字符</span>
          <el-tag v-if="hasChanges" size="small" type="warning">有未保存的更改</el-tag>
        </div>
      </div>

      <div class="content-section">
        <label class="section-label">分段内容</label>
        <el-input
          v-model="content"
          type="textarea"
          :rows="12"
          placeholder="请输入分段内容"
          class="content-textarea"
        />
      </div>

      <div class="metadata-section">
        <div class="section-title-row">
          <label class="section-label">元数据（可选）</label>
          <el-button size="small" text @click="metadata = {}">清空</el-button>
        </div>
        <div class="metadata-editor">
          <div v-for="(value, key) in metadata" :key="String(key)" class="metadata-item">
            <el-input :model-value="String(key)" disabled placeholder="键" class="meta-key" />
            <el-input
              :model-value="String(value)"
              placeholder="值"
              class="meta-value"
              @update:model-value="metadata[String(key)] = $event"
            />
            <el-button icon="Delete" circle text @click="delete metadata[String(key)]" />
          </div>
          <el-button icon="Plus" text @click="metadata[`field_${Object.keys(metadata).length}`] = ''">
            添加字段
          </el-button>
        </div>
      </div>

      <div class="editor-footer">
        <el-button @click="handleClose">取消</el-button>
        <el-button type="primary" :loading="saving" :disabled="!hasChanges" @click="handleSave">
          保存更改
        </el-button>
      </div>
    </div>
  </el-drawer>
</template>

<style lang="scss" scoped>
.editor-body {
  display: flex;
  flex-direction: column;
  gap: 20px;
  height: 100%;
}

.editor-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--el-border-color-light);
}

.chunk-info {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.content-stats {
  display: flex;
  align-items: center;
  gap: 12px;
}

.char-count {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.content-section,
.metadata-section {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.section-label {
  color: var(--el-text-color-primary);
  font-weight: 500;
  font-size: 14px;
}

.section-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.content-textarea {
  width: 100%;
}

:deep(.el-textarea__inner) {
  font-family: inherit;
  line-height: 1.6;
}

.metadata-editor {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  background: var(--el-fill-color-lighter);
}

.metadata-item {
  display: flex;
  align-items: center;
  gap: 8px;
}

.meta-key {
  width: 120px;
}

.meta-value {
  flex: 1;
}

.editor-footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  padding-top: 16px;
  margin-top: auto;
  border-top: 1px solid var(--el-border-color-light);
}

@media (max-width: 640px) {
  .editor-header {
    flex-direction: column;
    align-items: flex-start;
  }

  .meta-key {
    width: 80px;
  }
}
</style>