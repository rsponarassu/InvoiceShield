export type SoundEffect = 'click' | 'shift' | 'theme' | 'success' | 'alert' | 'notify' | 'seal'

let audioCtx: AudioContext | null = null
let soundEnabledState = true

try {
  const saved = window.localStorage.getItem('invoiceshield:sound')
  if (saved !== null) {
    soundEnabledState = saved === 'true'
  }
} catch {
  soundEnabledState = true
}

export function isSoundEnabled(): boolean {
  return soundEnabledState
}

export function setSoundEnabled(enabled: boolean): void {
  soundEnabledState = enabled
  try {
    window.localStorage.setItem('invoiceshield:sound', String(enabled))
  } catch {
    // Ignore storage errors in restricted contexts.
  }
}

function getContext(): AudioContext | null {
  if (typeof window === 'undefined') return null
  const Ctx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
  if (!Ctx) return null
  if (!audioCtx) {
    audioCtx = new Ctx()
  }
  if (audioCtx.state === 'suspended') {
    void audioCtx.resume().catch(() => {})
  }
  return audioCtx
}

function playTone(
  ctx: AudioContext,
  freq: number,
  startOffset: number,
  duration: number,
  type: OscillatorType,
  gainPeak: number,
  endFreq?: number,
): void {
  const now = ctx.currentTime + startOffset
  const osc = ctx.createOscillator()
  const gain = ctx.createGain()
  osc.type = type
  osc.frequency.setValueAtTime(freq, now)
  if (endFreq !== undefined) {
    osc.frequency.exponentialRampToValueAtTime(Math.max(40, endFreq), now + duration)
  }
  gain.gain.setValueAtTime(0.0001, now)
  gain.gain.linearRampToValueAtTime(gainPeak, now + Math.min(0.015, duration * 0.25))
  gain.gain.exponentialRampToValueAtTime(0.0001, now + duration)
  osc.connect(gain)
  gain.connect(ctx.destination)
  osc.start(now)
  osc.stop(now + duration + 0.02)
}

export function playSound(effect: SoundEffect, force = false): void {
  if (!force && !soundEnabledState) return
  const ctx = getContext()
  if (!ctx) return

  switch (effect) {
    case 'click':
      playTone(ctx, 640, 0, 0.045, 'sine', 0.035, 780)
      break
    case 'shift':
      playTone(ctx, 360, 0, 0.09, 'triangle', 0.04, 540)
      playTone(ctx, 540, 0.04, 0.08, 'sine', 0.025, 620)
      break
    case 'theme':
      playTone(ctx, 440, 0, 0.07, 'sine', 0.04, 660)
      playTone(ctx, 660, 0.05, 0.09, 'triangle', 0.03, 880)
      break
    case 'notify':
      playTone(ctx, 784, 0, 0.09, 'sine', 0.035)
      playTone(ctx, 1046.5, 0.07, 0.14, 'sine', 0.03)
      break
    case 'success':
      playTone(ctx, 523.25, 0, 0.09, 'sine', 0.04)
      playTone(ctx, 659.25, 0.06, 0.1, 'sine', 0.04)
      playTone(ctx, 783.99, 0.12, 0.18, 'triangle', 0.045)
      break
    case 'seal':
      playTone(ctx, 587.33, 0, 0.08, 'triangle', 0.04)
      playTone(ctx, 880, 0.06, 0.12, 'sine', 0.045)
      playTone(ctx, 1174.66, 0.12, 0.22, 'sine', 0.035)
      break
    case 'alert':
      playTone(ctx, 310, 0, 0.1, 'sawtooth', 0.028, 260)
      playTone(ctx, 240, 0.11, 0.15, 'triangle', 0.038, 190)
      break
  }
}
