/**
 * TypeScript mirror of the backend contracts in backend/app/forms/models.py
 * (docs/design-rules.md). Keep the two in step: a change there is a
 * change here. Coordinates are PDF points with the origin at the bottom-left.
 */

export type Lang = "gu" | "hi" | "en";
export type LanguageCode = "gu-IN" | "hi-IN" | "en-IN";

export interface LocalizedText {
  en: string;
  gu?: string | null;
  hi?: string | null;
}

export type FieldType =
  | "text" | "name" | "date" | "mobile_in" | "aadhaar" | "pan"
  | "ifsc" | "pincode" | "inr_amount" | "enum" | "bool";

export type FieldValue = string | number | boolean | null;

interface Positioned {
  anchor?: { text: string; occurrence: number } | null;
  dx: number;
  dy: number;
  x?: number | null;
  y?: number | null;
}
export interface CombPlacement extends Positioned { type: "comb"; cells: number; cell_width: number; height: number }
export interface LinePlacement extends Positioned { type: "line"; width: number; height: number }
export interface CheckboxOption extends Positioned { size: number }
export interface CheckboxGroupPlacement { type: "checkbox_group"; options: Record<string, CheckboxOption> }
export interface RegionPlacement extends Positioned { type: "region"; w: number; h: number }
export interface AcroFormPlacement { type: "acroform"; field_name: string }
export type Placement = CombPlacement | LinePlacement | CheckboxGroupPlacement | RegionPlacement | AcroFormPlacement;

export interface Render {
  case?: "upper" | "as_is" | null;
  font: "mono" | "sans";
  size: number;
  align: "left" | "center" | "right";
  format?: string | null;
  mark?: string | null;
  wrap_to: string[];
  leave_blank: boolean;
  reason?: string | null;
}

export interface FieldDef {
  id: string;
  page: number;
  type: FieldType | null;
  label: LocalizedText;
  placement: Placement;
  render: Render;
  max_chars?: number | null;
  options?: Record<string, LocalizedText> | null;
  verified: boolean;
}

export interface ServiceDef {
  label: LocalizedText;
  require: string[];
  skip: string[];
  ask_only_if: Record<string, string>;
  force: Record<string, FieldValue>;
  /** Boxes the customer may add if they want (email, PAN...). */
  optional?: string[];
}

export interface RuleDef {
  trigger?: string | null;
  effects: string[];
  note?: string | null;
  [extra: string]: unknown;
}

export interface PageSize { page: number; width: number; height: number }

export interface Bank { code: string; name: LocalizedText }

export interface FormSource {
  form_id: string;
  version: string;
  bank: Bank;
  title: LocalizedText;
  official_page?: string | null;
  pdf_url?: string | null;
  sha256: string;
  downloaded_at: string;
  pages: number;
  verified: boolean;
  verification_note?: string | null;
  specimen: boolean;
}

export interface FormSummary {
  form_id: string;
  version: string;
  bank: Bank;
  title: LocalizedText;
  pages: number;
  field_count: number;
  services: { id: string; label: LocalizedText }[];
  verified: boolean;
  specimen: boolean;
}

export interface FormDetail {
  form_id: string;
  source: FormSource;
  form_source: "bundled" | "live";
  pdf_path: string;
  page_sizes: PageSize[];
  fields: FieldDef[];
  services: Record<string, ServiceDef>;
  rules: Record<string, RuleDef>;
}

export type CapabilityMode = "local_key" | "keyless" | "key_not_set";
export type CapabilityName = "form_source" | "product_facts" | "stt" | "tts" | "llm" | "ocr" | "whatsapp" | "email";
export interface ProviderState { provider: string; ready: boolean; reason: string }
export interface CapabilityStatus {
  capability: CapabilityName;
  active_provider: string | null;
  mode: CapabilityMode;
  chain: ProviderState[];
}
export interface StatusResponse {
  app: string;
  version: string;
  keyless: boolean;
  basis: "configuration";
  capabilities: CapabilityStatus[];
  form_packs: { loaded: string[]; errors: { pack: string; error: string }[] };
}

export type AgentState =
  | "GREETING" | "CONSENT" | "BANK_PICK" | "SERVICE_PICK" | "EXPLAIN_PRODUCT" | "FORM_FETCH"
  | "EXPLAIN_REQUIREMENTS" | "DOCUMENTS" | "FILLING" | "SECTION_READ_BACK" | "FINAL_CONFIRM"
  | "RENDER_PDF" | "DELIVER" | "OPTIONAL_PICK";

export interface ApiErrorBody { code: string; message: string; details?: Record<string, unknown>[] | null }

/* ---- Sessions (the conversation engine, backend/app/forms/models.py; PR #3, 29 Nov) ---- */

export interface CreateSessionRequest { form_id?: string | null; service_id?: string | null; language?: LanguageCode | null }
/** `session_id` is the frozen contract; the other keys are B's additive extension (the opening line). */
export interface SessionCreated { session_id: string; state?: AgentState | null; language?: LanguageCode | null; agent_text?: string | null }
export interface TurnRequest { text: string; language_hint?: LanguageCode | null; source: "typed" | "voice" }
export interface FormUpdate { field_id: string; value: FieldValue; source: string }
export interface Progress { filled: number; required: number; skipped: number }
/** Contract section 5.4. A value arrives in form_updates as soon as it is heard (needs_confirm true); "no" sends value null. */
export interface TurnResponse {
  state: AgentState;
  language: LanguageCode;
  agent_text: string;
  current_field?: string | null;
  form_updates: FormUpdate[];
  progress: Progress;
  needs_confirm: boolean;
  error?: ApiErrorBody | null;
}
export interface SetLanguageRequest { language: LanguageCode }
/** GET /api/sessions/{id}. Aadhaar and PAN values are masked. */
export interface SessionView {
  session_id: string;
  state: AgentState;
  language: LanguageCode;
  language_locked: boolean;
  /** The chosen bank while its service (and so its form) is still open. */
  bank_code?: string | null;
  /** Spelling mode: the box whose name is being spelled, and the spelling last heard for it. */
  /** The account is being explained before filling: "area" (where is the branch) or "decide". */
  product_stage?: string | null;
  /** Optional boxes the customer can still add, in the order offered. */
  optional_fields?: string[];
  spelling_field?: string | null;
  last_heard?: string | null;
  form_id: string | null;
  service_id: string | null;
  current_field: string | null;
  agent_text: string | null;
  values: Record<string, FieldValue>;
  progress: Progress;
}
