<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { api, bytes } from './api'
import Icon from './Icon.vue'
import { useBeforeUnload } from './useBeforeUnload'

interface Video { name: string; size: number; version: string }
const emit = defineEmits<{ message: [value: string] }>()
const listing = ref({ items: [] as Video[], total: 0, page: 1, page_size: 60 })
const search = ref('')
const appliedSearch = ref('')
const selected = ref(new Map<string, Video>())
const targets = ref<Video[]>([])
const preview = ref<Video>()
const previewDialog = ref<HTMLDialogElement>()
const confirmDialog = ref<HTMLDialogElement>()
const loading = ref(false)
const recycling = ref(false)
const error = ref('')
const previewFailed = ref(false)
const blocked = computed(() => loading.value || recycling.value)
const lastPage = computed(() => Math.max(1, Math.ceil(listing.value.total / listing.value.page_size)))
const allOnPage = computed(() => listing.value.items.length > 0 && listing.value.items.every(isSelected))
const previewURL = computed(() => preview.value && `/api/videos/preview?${new URLSearchParams({ name: preview.value.name, version: preview.value.version })}`)
const reads = new AbortController()
useBeforeUnload(() => selected.value.size > 0)

async function load(page = listing.value.page) {
  if (reads.signal.aborted) return
  loading.value = true; error.value = ''
  try {
    listing.value = await api<typeof listing.value>(`/videos?${new URLSearchParams({ page: String(page), search: appliedSearch.value })}`, undefined, 'GET', reads.signal)
    for (const item of listing.value.items) if (!isSelected(item)) selected.value.delete(item.name)
  } catch (cause) { if (!reads.signal.aborted) error.value = (cause as Error).message }
  finally { loading.value = false }
}

function filter() {
  if (blocked.value) return
  if (search.value !== appliedSearch.value) {
    selected.value.clear()
    listing.value = { ...listing.value, items: [], total: 0, page: 1 }
  }
  appliedSearch.value = search.value
  void load(1)
}

function refresh() {
  selected.value.clear()
  void load()
}

function isSelected(item: Video) { return selected.value.get(item.name)?.version === item.version }

function select(item: Video, checked: boolean) {
  if (checked) selected.value.set(item.name, item)
  else selected.value.delete(item.name)
}

function selectPage() {
  const checked = !allOnPage.value
  for (const item of listing.value.items) select(item, checked)
}

async function openVideo(item: Video) {
  previewFailed.value = false
  preview.value = item
  await nextTick()
  previewDialog.value?.showModal()
}

function confirm() {
  targets.value = [...selected.value.values()]
  confirmDialog.value?.showModal()
}

async function recycle() {
  if (blocked.value) return
  recycling.value = true; error.value = ''
  const moved: string[] = []
  const failures: string[] = []
  try {
    for (let offset = 0; offset < targets.value.length; offset += 200) {
      const items = targets.value.slice(offset, offset + 200).map(({ name, version }) => ({ name, version }))
      const result = await api<{ moved: string[]; failures: { name: string; error: string }[] }>('/videos/recycle', { items })
      moved.push(...result.moved)
      failures.push(...result.failures.map(({ name, error }) => `${name}：${error}`))
    }
  } catch (cause) { failures.push((cause as Error).message) }
  finally {
    confirmDialog.value?.close()
    for (const name of moved) selected.value.delete(name)
    if (moved.length) {
      const removed = new Set(moved)
      listing.value.items = listing.value.items.filter(item => !removed.has(item.name))
      emit('message', `已回收 ${moved.length} 个本地视频`)
      await load()
    }
    error.value = [error.value, ...failures].filter(Boolean).join('；')
    recycling.value = false
  }
}

onMounted(() => void load())
onBeforeUnmount(() => reads.abort())
</script>

<template>
  <div class="video-toolbar">
    <form class="search-box" @submit.prevent="filter"><Icon name="search" :size="17" /><input v-model="search" type="search" maxlength="255" placeholder="搜索下载目录中的视频" aria-label="搜索视频文件名" :disabled="blocked" /><button class="text-button" :disabled="blocked">搜索</button></form>
    <button class="secondary" :disabled="blocked" @click="refresh"><Icon name="refresh" :size="16" />刷新视频</button>
    <span class="muted" role="status">{{ listing.total }} 个视频 · 已选 {{ selected.size }} 个</span>
  </div>
  <p v-if="error" class="notice error break-all" role="alert">{{ error }}</p>
  <div v-if="listing.items.length || selected.size" class="video-toolbar">
    <button class="secondary" :disabled="blocked || !listing.items.length" @click="selectPage">{{ allOnPage ? '取消本页选择' : '全选本页' }}</button>
    <button v-if="selected.size" class="text-button" :disabled="blocked" @click="selected.clear()">清空选择</button>
    <button class="danger" :disabled="blocked || !selected.size" @click="confirm"><Icon name="trash" :size="16" />回收所选</button>
  </div>
  <ul v-if="listing.items.length" class="video-list" :aria-busy="loading">
    <li v-for="item in listing.items" :key="item.name" class="video-row">
      <label :title="item.name"><input type="checkbox" :checked="isSelected(item)" :disabled="blocked" @change="select(item, ($event.target as HTMLInputElement).checked)" /><span>{{ item.name }}</span></label>
      <span class="muted whitespace-nowrap">{{ bytes(item.size) }}</span>
      <button class="text-button min-h-11 whitespace-nowrap" :aria-label="'预览 ' + item.name" :disabled="blocked" @click="openVideo(item)">预览</button>
    </li>
  </ul>
  <div v-else-if="!error" class="empty-list tall"><Icon name="video" :size="38" /><h2>{{ loading ? '正在读取视频…' : appliedSearch ? '没有匹配的视频' : '下载根目录暂时没有视频' }}</h2></div>
  <div v-if="lastPage > 1" class="pagination"><span>第 {{ listing.page }} / {{ lastPage }} 页</span><button class="secondary" :disabled="blocked || listing.page === 1" @click="load(listing.page - 1)">上一页</button><button class="secondary" :disabled="blocked || listing.page === lastPage" @click="load(listing.page + 1)">下一页</button></div>
  <dialog ref="previewDialog" class="task-dialog" aria-labelledby="local-video-title" @close="preview = undefined">
    <div class="section-heading"><h2 id="local-video-title" class="min-w-0 truncate" :title="preview?.name">{{ preview?.name }}</h2><button class="icon-button" aria-label="关闭视频预览" @click="previewDialog?.close()"><Icon name="close" /></button></div>
    <video v-if="preview && !previewFailed" :src="previewURL" class="block max-h-[65dvh] w-full bg-media" controls playsinline preload="metadata" @error="previewFailed = true" />
    <p v-if="previewFailed" class="notice error" role="alert">无法预览。文件可能已变化，或浏览器不支持此视频格式。仍可返回列表按文件名整理。</p>
  </dialog>
  <dialog ref="confirmDialog" class="task-dialog" aria-labelledby="video-recycle-title" @cancel="recycling && $event.preventDefault()">
    <h2 id="video-recycle-title">回收 {{ targets.length }} 个本地视频？</h2>
    <p class="my-3">文件移入项目回收站，15 天内可还原。云端文件不受影响。</p>
    <div class="recycle-confirm-list"><p v-for="item in targets" :key="item.name">{{ item.name }}</p></div>
    <div class="dialog-actions"><button class="secondary" :disabled="recycling" @click="confirmDialog?.close()">取消</button><button class="danger" :disabled="blocked" @click="recycle">{{ recycling ? '正在回收…' : '确认回收' }}</button></div>
  </dialog>
</template>

<style scoped>
@reference '../app/assets/main.css';
.video-toolbar { @apply mb-4 flex flex-wrap items-center gap-3; }
.video-toolbar button { @apply shrink-0 whitespace-nowrap; }
.video-toolbar .search-box { @apply min-w-0 max-w-full; flex: 0 1 320px; }
.video-list { @apply m-0 list-none rounded-panel bg-canvas px-3 sm:px-5; }
.video-row { @apply grid grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-3 border-b border-solid border-soft py-1 text-sm last:border-b-0; }
.video-row label { @apply flex min-h-11 min-w-0 cursor-pointer flex-row items-center gap-2; }
.video-row label span { @apply truncate; }
.video-row input { @apply size-[18px]; appearance: auto; accent-color: var(--color-primary); }
.video-row input::after { content: none; }
</style>
