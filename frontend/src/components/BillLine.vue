<template>
  <div class="bill-row" :class="{ 'meal-group': false }">
    <div class="bill-head">
      <div>
        <div class="bill-payee">
          {{ bill.raw_payee || categoryLabel(bill.category_code) }}
          <span class="pill blue">{{ categoryLabel(bill.category_code) }}</span>
          <span v-if="bill.sub_tag" class="pill">{{ subTagLabel(bill.sub_tag) }}</span>
          <span class="pill">{{ TX_TYPE_LABELS[bill.tx_type] || bill.tx_type }}</span>
          <span class="pill" :class="channelClass">{{ CHANNEL_LABELS[bill.channel] || bill.channel }}</span>
          <span v-if="bill.is_low_confidence" class="pill amber">低置信度</span>
          <span v-if="bill.is_manual_locked" class="pill">已锁定</span>
          <span v-if="bill.possible_duplicate_of" class="pill red">疑似重复 #{{ bill.possible_duplicate_of }}</span>
          <span v-if="bill.deleted_at" class="pill red">已删除</span>
        </div>
        <div class="bill-meta">
          {{ fmtTime(bill.pay_time) }} · 业务日 {{ bill.biz_date }}
          <template v-if="bill.account_from"> · {{ bill.account_from }}</template>
          <template v-if="bill.account_to"> → {{ bill.account_to }}</template>
          <template v-if="bill.related_bill_id"> · 关联原单 #{{ bill.related_bill_id }}</template>
          <template v-if="bill.suggested_related_bill_id"> · 候选关联 #{{ bill.suggested_related_bill_id }}</template>
          <template v-if="bill.rule_source"> · 规则 {{ RULE_LABELS[bill.rule_source] || bill.rule_source }}</template>
        </div>
        <div class="bill-meta" v-if="bill.raw_text">原文：{{ bill.raw_text }}</div>
        <div class="bill-meta" v-if="bill.note">备注：{{ bill.note }}</div>
      </div>
      <div style="text-align: right">
        <div class="bill-amount" :class="{ in: bill.direction === 'in' }">
          {{ bill.direction === 'in' ? '+' : '-' }}{{ formatYuan(bill.amount_cents) }}
        </div>
        <div v-if="showActions" class="btn-row" style="justify-content: flex-end; margin-top: 6px">
          <template v-if="!bill.deleted_at">
            <button class="btn small" @click="$emit('edit', bill)">微调</button>
            <button class="btn small danger" @click="$emit('delete', bill)">删除</button>
          </template>
          <button v-else class="btn small" @click="$emit('restore', bill)">恢复</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { categoryLabel } from '../store'
import {
  CHANNEL_LABELS,
  formatYuan,
  fmtTime,
  SUB_TAG_LABELS,
  TX_TYPE_LABELS
} from '../utils'

const props = defineProps({
  bill: { type: Object, required: true },
  showActions: { type: Boolean, default: true }
})
defineEmits(['edit', 'delete', 'restore'])

const RULE_LABELS = {
  keyword: '关键词',
  payee_map: '收款人映射',
  time_guess: '时间兜底',
  default: '默认',
  manual: '手工',
  recurring: '周期',
  import: 'CSV 补录'
}
const channelClass = computed(() => (props.bill.channel === 'manual' || props.bill.channel === 'recurring' ? 'green' : ''))
function subTagLabel(t) {
  return SUB_TAG_LABELS[t] || t
}
</script>
