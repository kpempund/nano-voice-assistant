const TEXT: Record<string, string> = {
  stt_error: "Speech recognition failed",
  llm_error: "Nano couldn't produce a reply",
  llm_auth: "The AI model rejected its sign-in. Check the token or API key in .env",
  llm_limit: "The AI model's usage limit is reached. Switch provider in Settings or try later",
  tts_error: "Speech output failed",
  tts_rate_limited: "Paxa rate limit reached. Try again in a moment",
}

export function errorText(code: string): string {
  return Object.hasOwn(TEXT, code) ? TEXT[code] : `Something went wrong (${code})`
}
