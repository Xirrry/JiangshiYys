<script setup>
defineProps({green:{type:Boolean,default:true},busy:Boolean,error:String});
defineEmits(['save']);
</script>
<template>
 <section class="play-mode-settings" aria-label="使用模式设置">
  <p class="hint">选择软件提供的功能，设置保存在本机。</p>
  <div class="play-mode-choices">
   <button type="button" class="play-mode-choice" :class="{selected:green}" :aria-pressed="green" :disabled="busy" @click="$emit('save',true)"><span class="play-mode-choice-heading"><strong>绿玩模式</strong><span class="play-mode-badge">默认</span><span class="play-mode-check" aria-hidden="true">{{green?'✓':''}}</span></span><span>手填角色信息、平安志同步、启动方案与窗口管理。</span><small>关闭游戏数据读取、设备组件及代理启动入口。</small></button>
   <button type="button" class="play-mode-choice" :class="{selected:!green}" :aria-pressed="!green" :disabled="busy" @click="$emit('save',false)"><span class="play-mode-choice-heading"><strong>数据模式</strong><span class="play-mode-check" aria-hidden="true">{{!green?'✓':''}}</span></span><span>在启动功能之外，提供日常、资源、悬赏和商店数据读取。</span><small>使用对应读取功能时，会访问游戏进程。</small></button>
  </div>
  <p v-if="busy" class="hint" role="status">正在保存使用模式…</p>
  <p v-if="error" class="error" role="alert">{{error}}</p>
 </section>
</template>
<style scoped>
.play-mode-settings{max-width:760px}.play-mode-choices{display:grid;gap:12px;margin-top:20px}.play-mode-choice{display:flex;flex-direction:column;align-items:stretch;gap:10px;text-align:left;padding:20px;border:1px solid var(--workspace-border,#ddceba);border-radius:10px;background:var(--workspace-paper,#fffcf6);color:inherit;white-space:normal;height:auto;line-height:1.65}.play-mode-choice.selected{border-color:var(--workspace-accent,#456052);box-shadow:inset 3px 0 var(--workspace-accent,#456052)}.play-mode-choice-heading{display:flex;align-items:center;gap:10px}.play-mode-choice strong{font-size:16px}.play-mode-choice small{font-size:12px;color:var(--workspace-muted,#8e7965)}.play-mode-badge{font-size:11px;padding:1px 7px;border-radius:10px;background:#e9eee3;color:#456052}.play-mode-check{margin-left:auto;color:var(--workspace-accent,#456052);width:18px}.play-mode-choice:focus-visible{outline:2px solid var(--workspace-accent,#456052);outline-offset:3px}
</style>
