import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../lib/firebase', () => ({
  auth: null,
  isFirebaseConfigured: false,
}))

import { authenticatedFetch, ensureGuestId } from '../lib/api'


describe('guest authentication transport', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('shares one guest-token request across concurrent callers', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ guest_id: 'guest.signature' }), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      }),
    )
    vi.stubGlobal('fetch', fetchMock)

    const [first, second] = await Promise.all([
      ensureGuestId({ force: true }),
      ensureGuestId(),
    ])

    expect(first).toBe('guest.signature')
    expect(second).toBe('guest.signature')
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('adopts a guest token created by another browser tab', async () => {
    let resolveTokenRequest
    const fetchMock = vi.fn().mockReturnValue(
      new Promise((resolve) => {
        resolveTokenRequest = resolve
      }),
    )
    vi.stubGlobal('fetch', fetchMock)

    const pending = ensureGuestId({ force: true })
    localStorage.setItem('guestId', 'other-tab.signature')
    resolveTokenRequest(
      new Response(JSON.stringify({ guest_id: 'unused.signature' }), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      }),
    )

    expect(await pending).toBe('other-tab.signature')
    expect(localStorage.getItem('guestId')).toBe('other-tab.signature')
  })

  it('replaces and retries a rejected stale guest token', async () => {
    localStorage.setItem('guestId', 'stale.signature')
    const guestHeaders = []
    const responses = [
      new Response(JSON.stringify({ detail: 'Invalid guest ID' }), {
        status: 400,
        headers: { 'content-type': 'application/json' },
      }),
      new Response(JSON.stringify({ guest_id: 'fresh.signature' }), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      }),
      new Response('{}', { status: 200 }),
    ]
    const fetchMock = vi.fn().mockImplementation((...args) => {
      const init = args[1] || {}
      guestHeaders.push(init.headers?.get?.('X-Guest-ID') || null)
      return Promise.resolve(responses.shift())
    })
    vi.stubGlobal('fetch', fetchMock)

    const response = await authenticatedFetch('/api/protected')

    expect(response.status).toBe(200)
    expect(fetchMock).toHaveBeenCalledTimes(3)
    expect(guestHeaders[0]).toBe('stale.signature')
    expect(guestHeaders[2]).toBe('fresh.signature')
    expect(localStorage.getItem('guestId')).toBe('fresh.signature')
  })
})
