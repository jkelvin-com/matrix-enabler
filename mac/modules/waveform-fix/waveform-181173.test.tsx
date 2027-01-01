// Optional upstream-style test for the patch. Not installed. To run it, copy it next to
// use-voice-conversation.ts in a Hermes checkout and run it with vitest.
import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { $autoSpeakReplies, $bargeInEnabled } from '@/store/voice-prefs'
import { fakeSharedMic } from '@/test/fake-shared-mic'

import type { MicRecording } from './use-mic-recorder'
import { useVoiceConversation } from './use-voice-conversation'

const mocks = vi.hoisted(() => ({
  playSpeechText: vi.fn(async (_text: string, _options: unknown) => true),
  monitor: vi.fn((_options: Record<string, any>) => () => undefined),
  startThinkingSound: vi.fn(),
  stopThinkingSound: vi.fn()
}))

vi.mock('@/lib/voice-barge-in', () => ({ monitorSpeechDuringPlayback: mocks.monitor }))
vi.mock('@/lib/voice-playback', () => ({
  markVoicePlaybackInterrupted: vi.fn(),
  playSpeechText: mocks.playSpeechText,
  startSpeechStream: vi.fn(async () => null),
  stopVoicePlayback: vi.fn(),
  takeVoicePlaybackInterrupted: vi.fn(() => false)
}))
vi.mock('@/lib/thinking-sound', () => ({
  startThinkingSound: mocks.startThinkingSound,
  stopThinkingSound: mocks.stopThinkingSound
}))
vi.mock('@/store/notifications', () => ({ notify: vi.fn(), notifyError: vi.fn() }))
vi.mock('@/i18n', () => ({
  useI18n: () => ({
    t: {
      notifications: {
        voice: {
          ackCode: 'Working on it.',
          ackDefault: 'One moment.',
          ackWeb: 'Checking that now.',
          fullAnswerInChat: 'The full answer is in the chat.'
        }
      }
    }
  })
}))

const micHandle = {
  cancel: vi.fn(),
  start: vi.fn(async () => undefined),
  stop: vi.fn<() => Promise<MicRecording | null>>(async () => null)
}

const shared = fakeSharedMic()
const { atom } = await import('nanostores')
const levelStore = atom(0)

vi.mock('./use-mic-recorder', () => ({
  openSharedMic: async () => shared.mic,
  useMicRecorder: () => ({ handle: micHandle, levelStore })
}))

let tool: null | string
let reply: null | { id: string; pending: boolean; text: string }

async function thinkingTurn() {
  let setBusy: (busy: boolean) => void = () => undefined

  const hook = renderHook(
    ({ busy }) =>
      useVoiceConversation({
        activeToolLabel: () => tool,
        busy,
        consumePendingResponse: vi.fn(),
        enabled: true,
        onSubmit: vi.fn(async () => setBusy(true)),
        onTranscribeAudio: async () => "what's the weather in Lisbon",
        pendingResponse: () => reply
      }),
    { initialProps: { busy: false } }
  )

  setBusy = busy => hook.rerender({ busy })

  await act(async () => {
    await hook.result.current.start()
  })
  await waitFor(() => expect(hook.result.current.status).toBe('listening'))
  micHandle.stop.mockResolvedValueOnce({ audio: new Blob(['q']), durationMs: 900, heardSpeech: true })
  await act(async () => {
    hook.result.current.stopTurn()
  })
  await waitFor(() => expect(hook.result.current.status).toBe('thinking'))

  return hook
}


beforeEach(() => {
  $autoSpeakReplies.set(true)
  $bargeInEnabled.set(true)
  vi.clearAllMocks()
  levelStore.set(0)
  tool = null
  reply = null
})
afterEach(() => {
  $autoSpeakReplies.set(false)
  cleanup()
})

describe('waveform while talking over a reply (#181173)', () => {
  it('follows the shared mic for the capture, then rests at 0', async () => {
    await thinkingTurn()
    await waitFor(() => expect(mocks.monitor).toHaveBeenCalled())
    const monitor = mocks.monitor.mock.calls.at(-1)![0]
    shared.emitLevel(0.5, 0)
    expect(levelStore.get()).toBe(0)
    act(() => monitor.onSpeech(false))
    shared.emitLevel(0.5, 16)
    expect(levelStore.get()).toBe(0.5)
    await act(async () => monitor.onUtterance({ audio: new Blob(['q']), durationMs: 900, heardSpeech: true }))
    expect(levelStore.get()).toBe(0)
    shared.emitLevel(0.7, 32)
    expect(levelStore.get()).toBe(0)
  })
})
