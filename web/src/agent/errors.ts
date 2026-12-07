const TEXT: Record<string, string> = {
  stt_error: "Speech recognition failed",
  llm_error: "Nano couldn't produce a reply",
  tts_error: "Speech output failed",
  tts_rate_limited: "Paxa rate limit reached. Try again in a moment",
}

export function errorText(code: string): string {
  return Object.hasOwn(TEXT, code) ? TEXT[code] : `Something went wrong (${code})`
}
