<template>
  <div class="holo-brain-wrapper" :class="{ 'theme-gold': theme === 'gold' }">
    <!-- 背景辐射光柱 -->
    <div class="holo-aura"></div>

    <!-- 高精细神经网络全息脑图 SVG：精准点线连接 + 丰富脑沟回纹路 -->
    <svg viewBox="0 0 360 212" class="holo-brain-svg" preserveAspectRatio="xMidYMid meet">
      <defs>
        <radialGradient :id="gradId" cx="50%" cy="46%" r="52%">
          <stop offset="0%" :stop-color="primaryColor" stop-opacity="0.56" />
          <stop offset="55%" :stop-color="secondaryColor" stop-opacity="0.22" />
          <stop offset="100%" stop-color="#03091a" stop-opacity="0" />
        </radialGradient>
        <linearGradient :id="beamId" x1="0%" y1="100%" x2="0%" y2="0%">
          <stop offset="0%" :stop-color="primaryColor" stop-opacity="0.34" />
          <stop offset="100%" :stop-color="primaryColor" stop-opacity="0" />
        </linearGradient>
        <filter :id="glowId" x="-25%" y="-25%" width="150%" height="150%">
          <feGaussianBlur stdDeviation="2.6" result="blur" />
          <feComposite in="SourceGraphic" in2="blur" operator="over" />
        </filter>
      </defs>

      <!-- 全息投影光束 -->
      <polygon points="120,192 240,192 316,22 44,22" :fill="`url(#${beamId})`" opacity="0.55" />

      <!-- 中央光晕 -->
      <circle cx="180" cy="112" r="108" :fill="`url(#${gradId})`" />

      <!-- 四角向外辐射的能量连接线 (精准从脑轮廓锚点出发) -->
      <g :stroke="primaryColor" stroke-width="1.15" stroke-dasharray="4,4" opacity="0.58">
        <line x1="100" y1="42" x2="18" y2="12" />
        <line x1="260" y1="42" x2="342" y2="12" />
        <line x1="88" y1="166" x2="18" y2="196" />
        <line x1="272" y1="166" x2="342" y2="196" />
      </g>

      <!-- 大脑左右半球外轮廓与中线沟 -->
      <g :filter="`url(#${glowId})`">
        <!-- 左脑轮廓 -->
        <path
          d="M176,28 C146,18 116,24 100,42 C82,46 66,64 68,86 C54,98 54,124 68,140 C66,162 84,180 108,182 C126,194 152,192 168,184 L176,184 Z"
          :fill="primaryColor"
          fill-opacity="0.14"
          :stroke="primaryColor"
          stroke-width="2.2"
          stroke-linejoin="round"
        />
        <!-- 右脑轮廓 -->
        <path
          d="M184,28 C214,18 244,24 260,42 C278,46 294,64 292,86 C306,98 306,124 292,140 C294,162 276,180 252,182 C234,194 208,192 192,184 L184,184 Z"
          :fill="primaryColor"
          fill-opacity="0.14"
          :stroke="primaryColor"
          stroke-width="2.2"
          stroke-linejoin="round"
        />
      </g>

      <!-- 丰富皮层脑沟回纹路 (Sulci / Gyri Folds) -->
      <g fill="none" :stroke="accentColor" stroke-width="1.15" opacity="0.58" stroke-linecap="round">
        <!-- 左脑沟回纹路 -->
        <path d="M138,26 C132,38 140,42 144,46" />
        <path d="M100,42 C108,50 104,58 108,62" />
        <path d="M68,86 C78,86 82,94 88,98" />
        <path d="M68,140 C78,136 84,140 92,138" />
        <path d="M108,182 C112,175 112,172 114,170" />
        <path d="M74,68 Q90,74 88,98" />
        <path d="M72,114 Q86,118 92,138" />
        <path d="M126,34 Q120,52 132,64" />
        <path d="M114,148 Q120,164 138,166" />
        <path d="M158,36 Q168,46 164,62" />
        <path d="M162,132 Q170,146 164,164" />

        <!-- 右脑镜像沟回纹路 (x' = 360 - x) -->
        <path d="M222,26 C228,38 220,42 216,46" />
        <path d="M260,42 C252,50 256,58 252,62" />
        <path d="M292,86 C282,86 278,94 272,98" />
        <path d="M292,140 C282,136 276,140 268,138" />
        <path d="M252,182 C248,175 248,172 246,170" />
        <path d="M286,68 Q270,74 272,98" />
        <path d="M288,114 Q274,118 268,138" />
        <path d="M234,34 Q240,52 228,64" />
        <path d="M246,148 Q240,164 222,166" />
        <path d="M202,36 Q192,46 196,62" />
        <path d="M198,132 Q190,146 196,164" />
      </g>

      <!-- 精确点对点神经网络连线 (每条线严格起止于节点坐标) -->
      <g fill="none" :stroke="primaryColor" stroke-width="1.35" opacity="0.9" stroke-linecap="round">
        <!-- 左脑主干网络: L1(144,46) L2(108,62) L3(146,78) L4(88,98) L5(126,108) L6(156,114) L7(92,138) L8(128,148) L9(156,154) L10(114,170) L11(148,174) -->
        <path d="M144,46 Q124,48 108,62" />
        <path d="M108,62 Q92,78 88,98" />
        <path d="M88,98 Q84,118 92,138" />
        <path d="M92,138 Q100,156 114,170" />
        <path d="M114,170 Q130,176 148,174" />

        <path d="M144,46 Q150,62 146,78" />
        <path d="M146,78 Q134,92 126,108" />
        <path d="M126,108 Q124,128 128,148" />
        <path d="M128,148 Q138,164 148,174" />

        <path d="M108,62 Q128,66 146,78" />
        <path d="M108,62 Q114,88 126,108" />
        <path d="M88,98 Q106,108 126,108" />
        <path d="M126,108 Q142,108 156,114" />
        <path d="M146,78 Q154,96 156,114" />
        <path d="M92,138 Q110,148 128,148" />
        <path d="M128,148 Q142,154 156,154" />
        <path d="M156,114 Q160,134 156,154" />
        <path d="M156,154 Q154,166 148,174" />
        <path d="M128,148 Q118,158 114,170" />

        <!-- 右脑镜像主干网络: R1(216,46) R2(252,62) R3(214,78) R4(272,98) R5(234,108) R6(204,114) R7(268,138) R8(232,148) R9(204,154) R10(246,170) R11(212,174) -->
        <path d="M216,46 Q236,48 252,62" />
        <path d="M252,62 Q268,78 272,98" />
        <path d="M272,98 Q276,118 268,138" />
        <path d="M268,138 Q260,156 246,170" />
        <path d="M246,170 Q230,176 212,174" />

        <path d="M216,46 Q210,62 214,78" />
        <path d="M214,78 Q226,92 234,108" />
        <path d="M234,108 Q236,128 232,148" />
        <path d="M232,148 Q222,164 212,174" />

        <path d="M252,62 Q232,66 214,78" />
        <path d="M252,62 Q246,88 234,108" />
        <path d="M272,98 Q254,108 234,108" />
        <path d="M234,108 Q218,108 204,114" />
        <path d="M214,78 Q206,96 204,114" />
        <path d="M268,138 Q250,148 232,148" />
        <path d="M232,148 Q218,154 204,154" />
        <path d="M204,114 Q200,134 204,154" />
        <path d="M204,154 Q206,166 212,174" />
        <path d="M232,148 Q242,158 246,170" />

        <!-- 跨半球胼胝体精准桥接线: C1(180,56) C2(180,92) C3(180,128) C4(180,162) -->
        <path d="M144,46 Q162,54 180,56 Q198,54 216,46" />
        <path d="M146,78 Q163,88 180,92 Q197,88 214,78" />
        <path d="M156,114 Q168,124 180,128 Q192,124 204,114" />
        <path d="M156,154 Q168,160 180,162 Q192,160 204,154" />
        <path d="M148,174 Q164,172 180,162 Q196,172 212,174" />
        <line x1="180" y1="56" x2="180" y2="162" stroke-width="1.5" />
      </g>

      <!-- 精准突触节点 (100%位于上方网络交叉点，绝无悬空点) -->
      <g class="synapse-nodes">
        <!-- 中线核心节点 -->
        <circle cx="180" cy="56" r="4.2" fill="#ffffff" />
        <circle cx="180" cy="92" r="5" :fill="primaryColor" />
        <circle cx="180" cy="128" r="4.2" fill="#ffffff" />
        <circle cx="180" cy="162" r="3.8" :fill="primaryColor" />

        <!-- 左脑精确交叉点 -->
        <circle cx="144" cy="46" r="3.2" :fill="primaryColor" class="pulse-dot d1" />
        <circle cx="108" cy="62" r="3.5" :fill="accentColor" class="pulse-dot d2" />
        <circle cx="146" cy="78" r="3.2" fill="#ffffff" class="pulse-dot d3" />
        <circle cx="88" cy="98" r="3.4" :fill="primaryColor" class="pulse-dot d1" />
        <circle cx="126" cy="108" r="4" fill="#ffffff" class="pulse-dot d2" />
        <circle cx="156" cy="114" r="3.2" :fill="accentColor" class="pulse-dot d3" />
        <circle cx="92" cy="138" r="3.4" :fill="primaryColor" class="pulse-dot d2" />
        <circle cx="128" cy="148" r="3.6" :fill="accentColor" class="pulse-dot d1" />
        <circle cx="156" cy="154" r="3.2" fill="#ffffff" class="pulse-dot d3" />
        <circle cx="114" cy="170" r="3" :fill="primaryColor" class="pulse-dot d1" />
        <circle cx="148" cy="174" r="3" :fill="accentColor" class="pulse-dot d2" />

        <!-- 右脑精确交叉点 -->
        <circle cx="216" cy="46" r="3.2" :fill="primaryColor" class="pulse-dot d2" />
        <circle cx="252" cy="62" r="3.5" :fill="accentColor" class="pulse-dot d1" />
        <circle cx="214" cy="78" r="3.2" fill="#ffffff" class="pulse-dot d2" />
        <circle cx="272" cy="98" r="3.4" :fill="primaryColor" class="pulse-dot d3" />
        <circle cx="234" cy="108" r="4" fill="#ffffff" class="pulse-dot d1" />
        <circle cx="204" cy="114" r="3.2" :fill="accentColor" class="pulse-dot d2" />
        <circle cx="268" cy="138" r="3.4" :fill="primaryColor" class="pulse-dot d1" />
        <circle cx="232" cy="148" r="3.6" :fill="accentColor" class="pulse-dot d3" />
        <circle cx="204" cy="154" r="3.2" fill="#ffffff" class="pulse-dot d2" />
        <circle cx="246" cy="170" r="3" :fill="primaryColor" class="pulse-dot d3" />
        <circle cx="212" cy="174" r="3" :fill="accentColor" class="pulse-dot d1" />
      </g>
    </svg>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    theme?: 'cyan' | 'gold'
  }>(),
  {
    theme: 'cyan'
  }
)

const uid = Math.random().toString(36).slice(2, 8)
const gradId = `brainGrad_${uid}`
const beamId = `brainBeam_${uid}`
const glowId = `brainGlow_${uid}`

const primaryColor = computed(() => (props.theme === 'gold' ? '#facc15' : '#00f0ff'))
const secondaryColor = computed(() => (props.theme === 'gold' ? '#f59e0b' : '#1e6fff'))
const accentColor = computed(() => (props.theme === 'gold' ? '#fef08a' : '#7dd3fc'))
</script>

<style scoped>
.holo-brain-wrapper {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
  pointer-events: none;
  user-select: none;
}

.holo-aura {
  position: absolute;
  width: 96%;
  aspect-ratio: 1 / 1;
  border-radius: 50%;
  background: radial-gradient(circle, rgba(0, 240, 255, 0.28) 0%, rgba(30, 111, 255, 0.12) 55%, transparent 74%);
  animation: auraBreath 3.5s ease-in-out infinite;
}

.theme-gold .holo-aura {
  background: radial-gradient(circle, rgba(250, 204, 21, 0.28) 0%, rgba(245, 158, 11, 0.12) 55%, transparent 74%);
}

.holo-brain-svg {
  width: 100%;
  max-width: 580px;
  max-height: 410px;
  height: 100%;
  z-index: 2;
  animation: brainFloat 4s ease-in-out infinite;
}

.pulse-dot {
  animation: dotBlink 2s ease-in-out infinite;
}
.d1 { animation-delay: 0.2s; }
.d2 { animation-delay: 0.7s; }
.d3 { animation-delay: 1.2s; }

@keyframes brainFloat {
  0%, 100% { transform: translateY(0px); }
  50% { transform: translateY(-3px); }
}

@keyframes auraBreath {
  0%, 100% { transform: scale(0.96); opacity: 0.85; }
  50% { transform: scale(1.05); opacity: 1; }
}

@keyframes dotBlink {
  0%, 100% { opacity: 0.45; }
  50% { opacity: 1; }
}
</style>
