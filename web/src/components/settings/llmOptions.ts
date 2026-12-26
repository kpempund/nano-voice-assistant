import type { Settings } from "@/api/types"

type Option = { value: string; label: string }
type Model = Option & { efforts: Option[] }

const EFFORTS: Option[] = [
  { value: "low", label: "Low (fastest)" },
  { value: "medium", label: "Medium" },
  { value: "high", label: "High" },
  { value: "xhigh", label: "Extra high" },
  { value: "max", label: "Max (slowest)" },
]
const WITH_NONE: Option[] = [{ value: "none", label: "None" }, ...EFFORTS]

/** Keep in step with CHOICES and EFFORTS in api/nano_api/settings_store.py. */
export const PROVIDERS: Record<
  Settings["llm_provider"],
  { label: string; hint: string; modelKey: "openai_model" | "claude_model"; models: Model[] }
> = {
  openai: {
    label: "OpenAI (API key)",
    hint: "Billed per use to OPENAI_API_KEY.",
    modelKey: "openai_model",
    models: [
      { value: "gpt-6-luna", label: "GPT-6 Luna (fastest)", efforts: WITH_NONE },
      { value: "gpt-6.2-sol", label: "GPT-6.2 Sol", efforts: EFFORTS },
      { value: "gpt-6.1-terra", label: "GPT-6.1 Terra", efforts: WITH_NONE },
    ],
  },
  claude_code: {
    label: "Claude Code (Claude plan)",
    hint: "Uses your Claude plan's limits, shared with your other Claude use. Needs CLAUDE_CODE_OAUTH_TOKEN.",
    modelKey: "claude_model",
    models: [
      { value: "claude-haiku-5-5", label: "Haiku 5.5 (fastest)", efforts: EFFORTS },
      { value: "claude-sonnet-5-6", label: "Sonnet 5.6", efforts: EFFORTS },
      { value: "claude-opus-5-6", label: "Opus 5.6 (slowest)", efforts: EFFORTS },
    ],
  },
}
