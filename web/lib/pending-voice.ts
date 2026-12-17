/**
 * Tiny in-memory handoff for a recorded voice clip between routes.
 *
 * The Home search box records a voice question in the tap gesture (so the mic
 * permission prompt is reliable), then navigates to /ask which transcribes and
 * answers it inline — the same flow the Ask composer uses. The blob is held in a
 * module variable (client-side navigation keeps the JS context alive) and taken
 * exactly once so a double effect-invoke can't reprocess it.
 */
let pending: Blob | null = null

export function setPendingVoice(blob: Blob): void {
  pending = blob
}

export function takePendingVoice(): Blob | null {
  const b = pending
  pending = null
  return b
}
