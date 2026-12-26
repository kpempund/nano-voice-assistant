import type { Settings } from "@/api/types"

type Option = { value: string; label: string }

/** Keep in step with CHOICES in api/nano_api/settings_store.py. */
export const PROVIDERS: Record<
  Settings["llm_provider"],
  { label: string; hint: string; modelKey: "openai_model" | "claude_model"; models: Option[] }
> = {
  openai: {
    label: "OpenAI (API key)",
    hint: "Billed per use to OPENAI_API_KEY.",
    modelKey: "openai_model",
    models: [
      { value: "gpt-6-luna", label: "GPT-6 Luna (fastest)" },
      { value: "gpt-6.2-sol", label: "GPT-6.2 Sol" },
      { value: "gpt-6.1-terra", label: "GPT-6.1 Terra" },
    ],
  },
  claude_code: {
    label: "Claude Code (Claude plan)",
    hint: "Uses your Claude plan's limits, shared with your other Claude use. Needs CLAUDE_CODE_OAUTH_TOKEN.",
    modelKey: "claude_model",
    models: [
      { value: "claude-haiku-5-5", label: "Haiku 5.5 (fastest)" },
      { value: "claude-sonnet-5-6", label: "Sonnet 5.6" },
      { value: "claude-opus-5-6", label: "Opus 5.6 (slowest)" },
    ],
  },
}
