import type { ChatPicture, ChatPictures } from "./pictures";
export type Gpu = {
  available: boolean; reason?: string; name?: string;
  total_mb?: number; used_mb?: number; free_mb?: number; util_pct?: number; temp_c?: number;
  power_w?: number; hot?: boolean;
};
export type LlmStatus = {
  state: "idle" | "loading" | "ready" | "error"; model_id: string | null; model_name: string | null;
  ctx: number; gpu_layers: number; est_mb: number; error: string; kv_cache?: string; fit_note?: string; speed_up?: string; vision?: boolean; can_see?: boolean; load_seconds?: number; cpu_moe?: number;
};
export type ImageEngine = { state: "off" | "starting" | "ready" | "error"; busy: boolean; error: string; parked?: boolean;
  vram_mb: number; jobs_busy: boolean };
export type Activity = { text: string; kind: "swap" | "image"; since: number } | null;
export type SystemInfo = { app: string; desktop?: boolean; version: string; gpu: Gpu; llm: LlmStatus; safety_mb: number;
  disk: { free: number; total: number }; image: ImageEngine; activity: Activity;
  chat_swapped_out: { model_id: string; ctx: number } | null; last_swap: LastSwap | null;
  helper_picked?: boolean;  // v0.37.1: the small helper model writes picture / clip prompts
  chat_autoload?: boolean;  // v0.33.6: nothing loaded, but Send loads your chat model by itself
  ram: { total_mb: number; available_mb: number }; ram_floor_mb: number;
  warm: { enabled: boolean; image_parked: boolean; image_engine_kept?: boolean; note: string;
    preload: { busy: boolean; file: string; last: { reason: string; state: string; size_mb: number; read_mb?: number; seconds?: number } | null } };
  job_switch: { to_name: string; back_name: string; cid: string } | null; training?: TrainRunning | null; updating?: boolean };
export type StorageLocation = { key: string; name: string; what: string; path: string; fs: string; fast: boolean;
  used_bytes: number; size_complete: boolean; free_bytes: number; total_bytes: number };
export type StorageInfo = { locations: StorageLocation[]; one_disk: boolean; desktop?: boolean };
export type SpeedResult = { key: string; read_mb_s: number; write_mb_s: number; rating: string; load_17gb_s: number };
export type LastSwap = { to: "chat" | "image" | "video"; seconds: number; warm: boolean; at: number;
  steps: { text: string; seconds: number }[] };
export type LookRecipe = { model_id?: string; style?: string; negative?: string; seed?: number; width?: number;
  height?: number; loras?: { id: string; strength: number }[]; image_id?: string; locked_at?: number };
export type KnownHow = "well" | "probably" | "maybe" | "unlikely";
export type TagHit = { tag: string; kind: "general" | "series" | "character" | "meta"; count: number; alias?: string; how?: KnownHow };
export type KnownChar = { tag: string; count: number; how: KnownHow };
export type Character = { id: string; name: string; avatar: string; description: string;
  system_prompt: string; greeting: string; look?: string; look_recipe?: LookRecipe; portrait?: string; wardrobe?: Wardrobe;
  voice?: { id?: string; speed?: number }; trained?: Trained };
export type Trained = { lora_id?: string; trigger?: string; strength?: number; at?: number; off?: boolean; images?: number;
  steps?: number; lora_name?: string; installed?: boolean; manual?: boolean };
export type TrainSettings = { preset: string; steps: number; rank: number; alpha: number; learning_rate: number; batch: number;
  resolution: number; strength: number; optimizer: string };
export type TrainProgress = { phase?: string; step?: number; steps?: number; eta_s?: number; sec_per_step?: number; loss?: number };
export type TrainOutfits = "same" | "varied" | "varied_nsfw";
export type TrainSession = { outfits?: TrainOutfits; id: string; character_id: string; name: string;
  state: "new" | "collecting" | "picking" | "preparing" | "training" | "done" | "error" | "cancelled";
  trigger: string; image_ids: string[]; picked: string[]; want: number; pictures_left: number; picture_status: string;
  progress: TrainProgress; error: string; code?: string; settings: TrainSettings; image_count?: number; lora_id?: string;
  elapsed_s?: number; started_at?: number; finished_at?: number; uploads?: number; draw_model_id?: string;
  saves?: { lora_id: string; step: number; final?: boolean; picked?: boolean; job_id?: string; job_state?: string; image_id?: string }[] };
export type TrainModel = { id: string; name: string; tree: string; tree_label: string; is_base: boolean; family?: string };
export type TrainChar = { character_id: string; name: string; session: TrainSession | null; ready: boolean;
  not_ready: "" | "no_lock" | "model_missing" | "wrong_family"; model_name: string; trained: Trained; default_trigger: string;
  styles?: { lora_id: string; tree: string; tree_label: string; name: string }[]; tree_label?: string;
  tuned?: { model_id: string; model_name: string; strength: number; main: boolean }[];  // v0.93.0
  bank?: { count: number; full: number; ids: string[] } };
export type ZimageTrainer = { state: string; step: string; error: string; done: number; total: number; ready: boolean; adapter: boolean };
export type SdxlTrainer = { state: string; step: string; error: string; ready: boolean; can_install: boolean };
export type TrainOverview = { installed: boolean; zimage_trainer?: ZimageTrainer; sdxl_trainer?: SdxlTrainer; running: TrainRunning | null;
  presets: Record<string, { label: string; passes: number; hint: string }>; defaults: TrainSettings; optimizers: string[];
  best: [number, number]; min: number; max: number; sec_per_step: number; prep_s: number; characters: TrainChar[];
  train_models?: TrainModel[]; family_bases?: Record<string, { name: string; civitai_model: number; size_gb: number }> };
export type TrainRunning = TrainProgress & { character_id: string; name: string; state: string };
export type WardrobeItem = { name: string; tags: string };
export type Wardrobe = { outfits?: WardrobeItem[]; expressions?: WardrobeItem[] };
export type TaggerStatus = { ready: boolean; downloading: boolean; done_mb: number; total_mb: number; error: string };
export type PictureLook = { look: string; dropped: string[]; known_tag: string; name: string; image_id: string };
export type CharacterDraft = Pick<Character, "name" | "avatar" | "description" | "system_prompt" | "greeting" | "look">;
export type Message = { id: string; role: "user" | "assistant" | "system"; content: string; conversation_id?: string;
  reasoning: string; model: string; created_at: number; truncated?: number; speaker?: string; attachments?: string;
  stats?: string };  // v0.52.0: JSON {secs, tokens, tps, steps}
export type Attachment = { id: string; kind: "image" | "file" | "video" | "audio"; name: string; bytes: number; width?: number; height?: number;
  chars?: number; pages?: number; tokens?: number; seconds?: number; state?: string; status?: string };
export const mediaUrl = (cid: string, aid: string) => `/api/conversations/${cid}/media/${aid}`;
const MEDIA_RE = /\.(mp4|webm|mov|mkv|m4v|avi|mp3|wav|m4a|ogg|flac|aac|opus)$/i;
/** v0.97.0 videos and recordings go up as they are (no 25 MB limit): Burrow watches and listens to them. */
export const isMedia = (f: File) => f.type.startsWith("video/") || f.type.startsWith("audio/") || MEDIA_RE.test(f.name);
export async function attachMedia(cid: string, f: File): Promise<Attachment> {
  const r = await fetch(`/api/conversations/${cid}/media?name=${encodeURIComponent(f.name)}&mime=${encodeURIComponent(f.type)}`,
    { method: "POST", body: f });
  if (!r.ok) {
    let d: any = {};
    try { d = await r.json(); } catch { /* not json */ }
    throw new ApiError(typeof d.detail === "string" ? d.detail : `Error ${r.status}`);
  }
  return r.json();
}
/** The pictures and files sent with a message (stored as JSON text). */
export function attachmentsOf(m: Message): Attachment[] {
  if (!m.attachments) return [];
  try { const v = JSON.parse(m.attachments); return Array.isArray(v) ? v : []; } catch { return []; }
}
export type Persona = { id: string; name: string; about: string };
export type Memory = { id: string; text: string; created_at: number; from_chat: string };
export type QuickReply = { label: string; text: string; send: boolean };
export type AboutYou = { personas: Persona[]; persona_default: string; memory_on: boolean; memories: Memory[];
  quick_replies: QuickReply[]; quick_on: "stories" | "all" | "off" };
export const attachmentUrl = (cid: string, aid: string) => `/api/conversations/${cid}/attachments/${aid}`;
/** v0.85.1 a chat's story facts: suggestions waiting for you, and the ones saved in its project. */
export interface FactsState {
  in_project: boolean; project_name: string; pending: string[]; saved: string[]; note_id: string;
  new_messages: number; upto: string;
}

export type Conversation = { id: string; title: string; character_id: string | null; system_prompt: string;
  settings: Record<string, unknown>; updated_at: number; messages?: Message[]; project_id?: string | null;
  summary?: string; summary_upto?: string; pinned?: boolean; created_at?: number; versions?: Versions; facts_upto?: string; facts_pending?: string[];
  busy?: boolean; story?: boolean; has_pictures?: boolean };
export type VersionInfo = { id: string; first_at: number; preview: string };
export type Versions = Record<string, VersionInfo[]>;
export type ArtifactItem = { id: string; title: string; type: "html" | "svg" | "mermaid" | "markdown" | "code"; language: string;
  conversation_id: string; chat_title: string; project_id: string | null; message_id: string; updated_at: number; versions: number; preview: string };
export type ReplyStyle = { id: string; name: string; blurb?: string; text: string; sample?: string; custom?: boolean };
export type StylesInfo = { styles: ReplyStyle[]; default: string };
export type StyleIn = { name: string; text: string; sample: string };
/** v0.97.0 one search across all your things: files, notes, calendar, spending, drafts, pictures and more. */
/** v0.100.0 one Library: everything Burrow made, newest first. */
export type LibraryKind = "picture" | "clip" | "sound" | "studio" | "3d" | "page" | "file";
export interface LibraryItem {
  kind: LibraryKind; id: string; title: string; at: number; thumb: string; file: string; open: string;
  sub?: string; seconds?: number; fav?: boolean; art?: { cid: string; id: string };
}
export interface LibraryList { items: LibraryItem[]; counts: Record<LibraryKind, number>; more: boolean }
export type AllHit = { where: string; title: string; text: string; when: string; open: { chat?: string; message?: string; href?: string } };
export type SearchHit = { conversation_id: string; message_id?: string; title: string; snippet: string; project_id: string | null; updated_at: number };
export type ProjectNote = { id: string; project_id: string; title: string; content: string; enabled: boolean; created_at: number;
  keys?: string };
export type Project = { id: string; name: string; icon: string; description: string; instructions: string;
  character_id: string | null; character_ids: string[]; notes: ProjectNote[]; chat_count: number; pinned?: boolean; color?: string;
  kind?: ProjectKind; created_at: number; updated_at: number; conversations?: Conversation[];
  defaults?: ProjectDefaults };
/** v0.77.0 what a project's chats used last. think/web: "on" | "off" | "auto". */
export type ProjectDefaults = { model_id?: string; style?: string; think?: string; web?: string };
export type ProjectIn = Partial<Pick<Project, "name" | "icon" | "description" | "instructions" | "character_id" | "character_ids" | "pinned" | "kind" | "defaults" | "color">>;
/** v0.45.1: what a project's chats are. "" = made before 0.45.1 (stories). */
export type ProjectKind = "" | "auto" | "story" | "assistant";
export type ContextInfo = { ctx: number; ctx_source: "loaded" | "resting" | "default"; reserve: number;
  parts: { instructions: number; project: number; summary: number; messages: number }; used: number; percent: number;
  messages_total: number; messages_summarized: number; messages_left_out: number; room_for_messages: number;
  summary: string; auto_compact: boolean; think: boolean; think_mode?: boolean | "auto"; web_mode?: boolean | "auto"; web_auto?: boolean };
export type FitLevel = "fits" | "tight" | "too_big" | "unknown";
export type InstalledModel = { id: string; repo: string; name: string; files: string[]; size_bytes: number;
  need_mb: number; fit: FitLevel; fit_text: string; loaded: boolean; meta?: ModelMeta; can_see?: boolean;
  unsupported?: boolean; unsupported_text?: string;
  info: { architecture?: string; context_length?: number; layers?: number } };
export type HubResult = { repo: string; author: string; name: string; downloads: number; likes: number;
  updated: string; gated: boolean; tags: string[]; arch?: string; unsupported?: boolean; unsupported_text?: string };
export type HubFile = { key: string; files: string[]; size_bytes: number; oids: Record<string, string>;
  quant: string; parts: number; need_mb: number; fit: FitLevel; fit_text: string; recommended?: boolean;
  room_for_images?: boolean; ram_recommended?: boolean; ram_mb?: number; lazy_bytes?: number; ram_need_mb?: number; variant?: string;
  model_id: string; installed: boolean; arch?: string; unsupported?: boolean; unsupported_text?: string };
export type HubRepo = { repo: string; gated: boolean; license: string; tags: string[]; budget_mb: number;
  ctx: number; files: HubFile[]; vision?: HubVision | null; gpu_name?: string; gpu_total_mb?: number; ram_total_mb?: number; arch?: string; unsupported?: boolean; unsupported_text?: string };
export type MemoryLimit = { auto: boolean; value_mb: number; max_mb: number; min_mb: number; card_max_mb: number;
  ram_max_mb: number; card_mb: number; ram_mb: number; gpu_name: string; gpu_total_mb: number; ram_total_mb: number;
  safety_mb: number };
export type HubVision = { path: string; size_bytes: number; oid: string };
export type Download = { id: string; model_id: string; repo: string; name: string; total: number; kind?: "llm" | "image";
  downloaded: number; speed: number; state: "queued" | "downloading" | "done" | "error" | "cancelled" | "paused"; error: string;
  position?: number };
export type SpeedTest = { tok_s: number; tokens: number; first_s: number; rating: string; ctx?: number; tested_at: number };
export type ModelMeta = { favorite?: boolean; speed?: SpeedTest; last_used?: number; [k: string]: any };
export type Leftover = { path: string; name: string; size_bytes: number; why: string };
export type CleanupModel = { id: string; kind: string; name: string; size_bytes: number; last_used: number;
  installed_at: number; idle_days: number; unused: boolean };
export type CleanupInfo = { leftovers: Leftover[]; leftover_bytes: number; models: CleanupModel[]; unused_bytes: number; old_days: number };
export type UseGroup = { key: string; name: string; kind: "yours" | "app"; bytes: number };
export type SafeItem = { key: string; name: string; what: string; bytes: number };
export type Breakdown = { total_bytes: number; groups: UseGroup[]; safe: SafeItem[]; safe_bytes: number;
  docker: { available: boolean; note: string }; desktop?: boolean };
export type YourModel = CleanupModel & { group: "chat" | "picture" | "lora" | "helper"; favorite: boolean; warnings: string[] };
export type YourPicture = { id: string; bytes: number; width: number; height: number; favorite: boolean; created_at: number;
  hidden: boolean; in_chat: boolean; locked_by: string };
export type YourFile = { key: string; name: string; bytes: number; what: string };
export type Yours = { models: YourModel[]; pictures: YourPicture[]; files: YourFile[] };
export type FreeResult = { freed: string[]; ram_before_mb: number; ram_after_mb: number; message: string };
export type OnlineChecks = "updates" | "off" | "all";
export type Settings = { hf_token_set: boolean; hf_token_hint: string; default_ctx: number; online_checks: OnlineChecks;
  civitai_token_set: boolean; civitai_token_hint: string; civitai_nsfw: boolean; auto_swap: boolean; auto_compact: boolean; auto_continue?: boolean; auto_load_on_start?: boolean; keep_warm: boolean;
  artifacts: boolean; pictures: boolean; web_auto?: boolean; face_fix: boolean; look_check: boolean; clip_check?: boolean; scene_check?: boolean; scene_check_redraw?: boolean; selfcheck_judge?: boolean; story_refs?: boolean; auto_character_voices?: boolean; voice_moods?: boolean; both_sides?: boolean; light_text_reader?: boolean; face_match?: boolean; look_tune?: boolean; learn_usuals?: boolean; best_model_auto?: boolean; picture_check?: boolean; story_keeper: boolean; auto_picture_model: boolean; split_people: boolean; people_two_pass: boolean; chat_pick4: boolean; extra_draws?: boolean; quick_test: boolean; fix_people: boolean; chat_pose: boolean; auto_negative: boolean; add_words: boolean; blank_bubbles: boolean; retry_people: boolean; pose_reader: { ready: boolean; downloading: boolean; error: string }; auto_negative_about: string; face_finder: { ready: boolean; error: string }; job_switch: boolean; builder_model: string; builder_auto: { id: string; name: string } | null;
  generation: { temperature: number; top_p: number; min_p: number; max_tokens: number };
  sampling_mode: "model" | "mine"; no_repeat: NoRepeat; fast_replies: boolean;
  sampling_now: { model: string; label: string; temperature: number; top_p: number | null; top_k: number | null;
    min_p: number | null; speed_up: string } | null;
  auto_update: AutoUpdate };
export type NoRepeat = "stories" | "all" | "off";
export type AutoUpdate = { on: boolean; waiting: string; local_time: string; clock_known: boolean;
  last: { from: string; to: string; at: number } | null };
export type ChangeEntry = { version: string; date: string; notes: string };
export type LoadPlan = { need_mb: number; budget_mb: number; level: FitLevel; message: string;
  max_context: number; suggested_ctx: number | null; partial_layers: number | null;
  ram_needed_mb?: number; ram_short?: boolean };

export type UpdateInfo = { current: string; latest: string | null; available: boolean; can_update: boolean;
  error: string; notes: { version: string; notes: string }[]; minutes?: [number, number]; skipped?: boolean;
  desktop?: boolean };  // v0.34.1: the desktop app (updates with its installer)
export type UpdateStatus = { state: "idle" | "running" | "ok" | "failed"; log: string; step: number; steps: number;
  label: string; percent: number; quiet_s: number };


// ---------- images (Stage 2) ----------
export type ImageKind = "checkpoint" | "diffusion_model" | "lora" | "vae" | "text_encoder" | "controlnet";
export type SizePreset = { label: string; width: number; height: number };
export type ImageDefaults = { steps: number; cfg: number; sampler: string; scheduler: string; clip_skip?: number;
  guidance?: number; shift?: number; width: number; height: number };
export type ImageModel = { id: string; kind: ImageKind; repo: string; name: string; files: string[]; size_bytes: number;
  meta: { family?: string; variant?: string; base_model?: string; trained_words?: string[]; suggested_strength?: number | null;
    preview?: { url: string; adult: boolean } | null; source?: string; helper?: string };
  family: string; family_label: string; supported: boolean; tree?: string; tree_label?: string; base_id?: string;
  defaults?: ImageDefaults; presets?: SizePreset[]; missing_helpers?: string[]; helper_labels?: string[];
  need_mb?: number; min_mb?: number; negative?: boolean };
export type ImageOptions = { samplers: string[]; schedulers: string[];
  families: Record<string, { label: string; negative: boolean; presets: SizePreset[]; defaults: Partial<ImageDefaults> }>;
  helpers: Record<string, { label: string; size_mb: number; installed: boolean }>;
  styles: Record<string, ImageStyle> };
export type LoraPick = { id: string; strength: number; enabled: boolean };
export type ImageParams = { mask_image?: string | null; model_id: string; prompt: string; negative: string; width: number; height: number;
  batch: number; steps?: number | null; cfg?: number | null; sampler?: string | null; scheduler?: string | null;
  seed: number; clip_skip?: number | null; guidance?: number | null; shift?: number | null; loras: LoraPick[];
  init_image?: string | null; denoise?: number | null; style?: string | null; character_ids?: string[];
  people?: string; tamer?: boolean;
  layout?: "" | "side" | "front0" | "front1"; pose?: PosePick | null; pose_strength?: number | null; fix_people?: boolean | null };
/** A pose guide: a ready-made one, or one read from a picture (18 [x, y] points per person, as shares of it). */
export type PosePoint = [number, number] | null;
export type PosePick = { preset?: string; people?: PosePoint[][]; aspect?: number };
export type PosePreset = { key: string; label: string; people_count: number; layout: string; people: PosePoint[][] };
export type ImageStyle = { label: string; about: string; families: string[]; prefix: string; negative: string;
  settings: Partial<ImageDefaults>; presets: SizePreset[]; people: string[]; adult_only: boolean; tamer_tag?: string;
  example?: string; recommended?: { source: string; civitai_model: number; name: string; size_gb: number } };
export type ModelUpdate = { update: boolean; error?: string; source?: string; version_name?: string; base_model?: string;
  size_bytes?: number; need_mb?: number; fit?: FitLevel; have_newer?: boolean };
export type GalleryImage = { id: string; file: string; width: number; height: number; prompt: string; favorite: boolean;
  created_at: number; params: Record<string, any> };
export type Letter = { x: number; y: number; text: string; font: "comic" | "shout"; caps: boolean; scale: number };
export type BubbleInfo = { base_id: string; width: number; height: number; lettered: boolean; letters: Letter[];
  bubbles: { x: number; y: number; w: number; h: number; cx: number; cy: number; points: number[][] }[] };
export type ImageJob = { id: string; state: "queued" | "preparing" | "running" | "done" | "error" | "cancelled";
  status: string; model_name: string; step: number; steps: number; images: GalleryImage[]; error: string; code: string;
  details: any; created_at: number; has_preview: boolean; preview_n?: number; batch: number; params: ImageParams;
  eta_s?: number | null; wait_s?: number | null; lora_notes?: string[]; moved_up?: boolean;
  timeline?: { parts: { what: string; seconds: number; slowest?: boolean }[]; total: number; why?: string;
    fix?: { label: string; action: string; key?: string; value?: unknown; to?: string } | null } };

/** How well a LoRA works on an image model (mirrors backend lineage.fit): exact | good | weak | no | unknown. */
export function loraFit(l: ImageModel, m?: ImageModel | null): "exact" | "good" | "weak" | "no" | "unknown" {
  if (!m) return "unknown";
  if (l.family && m.family && l.family !== m.family) return "no";
  if (l.base_id && l.base_id === m.id) return "exact";
  if (!l.tree || !m.tree) return "unknown";
  return l.tree === m.tree ? "good" : "weak";
}
export type CivitaiFile = { id: number; name: string; size_bytes: number; primary: boolean; fp: string; size: string;
  model_id: string; installed: boolean };
export type CivitaiVersion = { id: number; name: string; base_model: string; family: string; trained_words: string[];
  suggested_strength?: number | null;
  files: CivitaiFile[]; preview: { url: string; adult: boolean } | null };
export type CivitaiModel = { id: number; name: string; type: "checkpoint" | "lora"; nsfw: boolean; creator: string;
  downloads: number; likes: number; base_model: string; family: string; preview: { url: string; adult: boolean } | null;
  tags: string[]; versions: CivitaiVersion[] };
export type ReadyCopy = { repo: string; label: string };
export type HfImageResult = { repo: string; author: string; name: string; downloads: number; likes: number;
  updated: string; gated: boolean; family: string; tags: string[]; format?: "safetensors" | "gguf" | "";
  unsupported?: boolean; unsupported_text?: string; ready_copy?: ReadyCopy | null };
export type HfImageFile = { path: string; size_bytes: number; oid: string; kind: ImageKind; family: string; model_id: string;
  installed: boolean; format?: "safetensors" | "gguf"; quant?: string; need_mb?: number;
  fit?: "fits" | "slow" | "too_big"; best?: boolean };
export type HfImageRepo = { repo: string; gated: boolean; family: string; license: string; diffusers_only: boolean;
  unsupported?: boolean; unsupported_text?: string; ready_copy?: ReadyCopy | null; budget_mb?: number;
  files: HfImageFile[] };

// ---- video (Stage 5) ----
export type VideoFileDl = { state: string; downloaded: number; total: number; speed: number; error: string; id: string } | null;
export type VideoEngine = { key: string; label: string; short: string; about: string; modes: ("image" | "text")[];
  recommended: boolean; baked?: boolean; fps: number; ready: boolean; size_mb: number; missing_mb: number; downloading: boolean;
  need_mb: number; min_mb: number; fit: string;
  files: { key: string; label: string; size_mb: number; installed: boolean; download: VideoFileDl }[] };
export type VideoEngines = { engines: VideoEngine[]; speeds: Record<string, number>; default_motion: string; negative: string };
export type VideoLora = { key: string; name: string; files: { id: string; file: string; half: string }[]; size_bytes: number;
  base_model: string; engines: string[]; trained_words: string[]; preview: { url: string; adult: boolean } | null };
export type VideoLoraPick = { key: string; strength: number; enabled: boolean };
export type Clip = { id: string; file: string; image_id: string; prompt: string; params: Record<string, any>; width: number;
  height: number; frames: number; fps: number; seconds: number; favorite: boolean; created_at: number };
export type VideoParams = { engine: string; quality: "fast" | "hd"; prompt: string; negative?: string; image_id?: string;
  start_image?: string; shape?: string; seconds: number; seed?: number; loras: VideoLoraPick[]; anime?: boolean | null;
  speedup?: boolean; lively?: boolean; steps?: number | null; cfg?: number | null; shift?: number | null; long_side?: number | null;
  then?: string[]; extend_of?: string;
  picture?: { model_id: string; prompt: string; style?: string; character_ids?: string[]; width?: number; height?: number } };
export type VideoJob = { id: string; state: "queued" | "preparing" | "drawing" | "running" | "done" | "error" | "cancelled";
  status: string; params: VideoParams; error: string; code: string; created_at: number; step: number; total_steps: number;
  video: Clip | null; has_preview: boolean; preview_n?: number; label: string; image_id: string; eta_s?: number | null;
  width?: number; height?: number };
export const clipUrl = (id: string) => `/api/videos/${id}/file`;

export class ApiError extends Error {
  constructor(message: string, public code = "", public details: any = null) { super(message); }
}

/** The last few errors the page saw, for the "Copy for Claude" report. */
export const recentErrors: string[] = [];
export function noteError(msg: string, where = "") {
  const t = new Date().toLocaleTimeString();
  recentErrors.push(`${t} ${where ? where + ": " : ""}${msg}`.slice(0, 600));
  if (recentErrors.length > 15) recentErrors.shift();
}

// v0.99.0 long clips from one picture (FastPAN2)
export type LongClipStatus = EditorStatus & { template: boolean; test_seconds: number;
  safety: { ok?: boolean; ram_low_mb?: number; vram_peak_mb?: number; max_seconds?: number; at?: number } };
export type KitJob = { id: string; kit: string; label: string; state: string; status: string; error: string;
  step: number; steps: number; result: unknown; created_at: number };
export type EditorStatus = { ready: boolean; downloading: boolean; size_mb: number; missing_mb: number; licence: string;
  fit: string; need_mb: number; min_mb: number;
  files: { key: string; label: string; size_mb: number; installed: boolean; download: { state: string; downloaded: number; total: number; error: string } | null }[];
  // v0.99.0: the sharper editor for changing one picture (Ideogram 4.6 Dev, gated on Hugging Face)
  ideogram?: EditorStatus & { terms_url: string; hf_token_set: boolean; gated_error: boolean } };
export type EditJob = { engine?: string; id: string; state: string; status: string; error: string; step: number; steps: number;
  has_preview: boolean; preview_n?: number; image: GalleryImage | null };
export type KeeperPerson = { name: string; wearing?: string; condition?: string; feelings?: string };
export type MapStep = { id: string; role: string; text: string; forks: MapBranch[] };
export type MapBranch = { id: string; steps: MapStep[]; size: number };
export type MapPlace = { name: string; about?: string; where?: string; x?: number | null; y?: number | null };
export type StoryMap = {
  events: { msg: string; text: string; place: string }[]; relations: { a: string; b: string; feeling: string; score: number }[];
  places: MapPlace[]; upto: string; style: string; updated_at: number; unread: number;
  map: { job_id?: string; state?: string; status?: string; image_id?: string; error?: string };
  job: { state: string; step?: number; steps?: number; status?: string; error?: string };
  paths: { current: MapBranch; start_forks: MapBranch[]; count: number };
};
export type KeeperSheet = { on: boolean | null; enabled: boolean; story: boolean; people: KeeperPerson[]; events: string[]; upto: string; updated_at: number };

export type Mention = { kind: "character" | "project" | "chat"; id: string; name: string; hint: string };

export async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  let r: Response;
  try {
    r = await fetch(path, {
      method, headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    noteError("Can't reach Burrow", `${method} ${path}`);
    throw new ApiError("Can't reach Burrow. Is it still running?");
  }
  if (!r.ok) {
    let data: any = {};
    try { data = await r.json(); } catch { /* not json */ }
    if (r.status === 401 && data.code === "locked") window.dispatchEvent(new Event("burrow-locked"));
    const detail = typeof data.detail === "string" ? data.detail
      : Array.isArray(data.detail) ? data.detail.map((d: any) => d.msg).join(", ") : `Error ${r.status}`;
    if (r.status !== 401) noteError(detail, `${method} ${path.split("?")[0]}`);
    throw new ApiError(detail, data.code, data.details);
  }
  return r.json();
}

export type LockStatus = { pin_set: boolean; unlocked: boolean; blur: boolean; wait_s: number };
export type PhoneStatus = { available: boolean; wanted: boolean; on: boolean; pin_set: boolean; pending: boolean;
  port: number; last_log: string; restarting?: boolean; desktop?: boolean };
export type BackupEstimate = { with_pictures: { pictures: number; size_bytes: number }; without_pictures: { pictures: number; size_bytes: number };
  trained?: { count: number; size_bytes: number } };
/** The backup folder Burrow itself saves into (any browser). */
export type PcFolder = { available: boolean; path: string; cloud?: boolean };
export type PcBackup = { name: string; size_bytes: number; modified: number };
export type RestoreResult = { ok: boolean; pictures_added: number; trained_added?: number; from_version: string; created_at: number;
  missing_models: string[]; saved_before: string };

/** Send a backup .zip as the raw request body (it can be several GB, so no form). */
export async function restoreBackup(file: File): Promise<RestoreResult> {
  let r: Response;
  try { r = await fetch("/api/restore", { method: "POST", headers: { "Content-Type": "application/zip" }, body: file }); }
  catch { throw new ApiError("Can't reach Burrow. Is it still running?"); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new ApiError(typeof data.detail === "string" ? data.detail : `Error ${r.status}`);
  return data;
}


// ---------- coding helper (Stage 8) ----------
export type CodeSettings = { code_model: string; code_ctx: number; code_mem_mb: number; code_timeout_min: number;
  code_fail_limit: number; code_think: boolean; code_instructions: string; code_web_default: boolean;
  coding_mode: boolean; code_self_check: boolean; code_auto_build: boolean; code_long_jobs: boolean; page_check?: boolean; three_looks?: boolean; models: { id: string; name: string }[]; auto_name: string; test_in_game?: boolean };
export type CodeProject = { id: string; name: string; starter: string; created_at: number; updated_at: number; burrow_project?: string | null };
export type CodeFile = { path: string; dir: boolean; depth: number; size?: number; heavy?: boolean };
export type CodeTaskInfo = { id: string; title: string; state: string; created_at: number; updated_at: number };
export type CodeProjectFull = CodeProject & { tasks: CodeTaskInfo[]; files: CodeFile[];
  jars: { path: string; name: string; size: number; at: number }[] };
export type CodeEvent = { n: number; t: number; kind: string; text?: string; state?: string; steps?: { text: string; done: boolean }[];
  path?: string; action?: string; diff?: string; note?: string; command?: string; why?: string; internet?: boolean;
  output?: string; exit?: number | null; seconds?: number; chars?: number; what?: string; target?: string;
  results?: { title: string; url: string; snippet: string }[] };
export type CodeTask = { id: string; project_id: string; title: string; state: string; rev: number; events: CodeEvent[];
  plan: { text: string; done: boolean; doing?: boolean }[]; allow_edits: boolean; allow_runs: boolean; allow_web?: boolean; mode?: "talk" | "build"; model: string };
export type CodeStatus = { sandbox: { ready: boolean; docker: boolean; api_ok: boolean; image: boolean; note: string; can_setup?: boolean; windows?: boolean; locked?: boolean;
  setup: { running: boolean; log: string; error: string; elapsed_s: number } };
  model: { id: string; name: string } | null; busy: string | null;
  starters: { id: string; label: string; about: string }[]; limits: { mem_mb: number; cpus: number; timeout_min: number } };

export const api = {
  codeSettings: () => req<CodeSettings>("GET", "/api/code/settings"),
  saveCodeSettings: (s: Partial<CodeSettings>) => req<CodeSettings>("PUT", "/api/code/settings", s),
  codeStatus: () => req<CodeStatus>("GET", "/api/code/status"),
  codeSetup: () => req<unknown>("POST", "/api/code/sandbox/setup"),
  codeProjects: (burrowProject = "") => req<CodeProject[]>("GET", `/api/code/projects${burrowProject ? `?burrow_project=${burrowProject}` : ""}`),
  codeStart: (text: string, web: boolean, burrow_project?: string) => req<{ project: CodeProject; task: string }>("POST", "/api/code/start", { text, web, burrow_project }),
  codeFromChat: (conversation_id: string, message_id?: string, build = false, test = false) => req<{ project: CodeProject; task: string }>("POST", "/api/code/from-chat", { conversation_id, message_id, build, test }),
  codeBuild: (tid: string) => req<unknown>("POST", `/api/code/tasks/${tid}/build`),
  codeResume: (tid: string) => req<{ ok: boolean; step: number }>("POST", `/api/code/tasks/${tid}/resume`),
  codeNewProject: (name: string, starter: string) => req<{ project: CodeProject; task: string | null }>("POST", "/api/code/projects", { name, starter }),
  codeProject: (id: string) => req<CodeProjectFull>("GET", `/api/code/projects/${id}`),
  codeRename: (id: string, name: string) => req<CodeProject>("PATCH", `/api/code/projects/${id}`, { name }),
  codeDelete: (id: string) => req<unknown>("DELETE", `/api/code/projects/${id}?confirm=delete`),
  codeFile: (id: string, path: string) => req<{ text?: string; binary?: boolean; size: number }>("GET", `/api/code/projects/${id}/file?path=${encodeURIComponent(path)}`),
  codePreview: (id: string, path: string) => req<{ html: string; kind: "html" | "svg" }>("GET", `/api/code/projects/${id}/preview?path=${encodeURIComponent(path)}`),
  codeNewTask: (id: string, text: string, mode: "talk" | "build" = "build") => req<{ id: string }>("POST", `/api/code/projects/${id}/tasks`, { text, mode }),
  codeTask: (tid: string, rev = -1) => req<({ changed: false; rev: number }) | ({ changed: true } & CodeTask)>("GET", `/api/code/tasks/${tid}?rev=${rev}`),
  codeSay: (tid: string, text: string) => req<unknown>("POST", `/api/code/tasks/${tid}/say`, { text }),
  codeAnswer: (tid: string, body: { event: number; allow: boolean; note?: string; internet?: boolean; all_edits?: boolean; all_runs?: boolean; all_web?: boolean }) =>
    req<unknown>("POST", `/api/code/tasks/${tid}/answer`, body),
  codeStop: (tid: string) => req<unknown>("POST", `/api/code/tasks/${tid}/stop`),
  codeTrust: (tid: string, body: { allow_edits?: boolean; allow_runs?: boolean; allow_web?: boolean }) => req<unknown>("POST", `/api/code/tasks/${tid}/trust`, body),
  codeDeleteTask: (tid: string) => req<unknown>("DELETE", `/api/code/tasks/${tid}`),
  system: () => req<SystemInfo>("GET", "/api/system"),
  settings: () => req<Settings>("GET", "/api/settings"),
  saveSettings: (s: Partial<{ hf_token: string; default_ctx: number; generation: Settings["generation"];
    civitai_token: string; civitai_nsfw: boolean; auto_swap: boolean; auto_compact: boolean; auto_continue?: boolean; auto_load_on_start?: boolean; keep_warm: boolean;
    artifacts: boolean; pictures: boolean; web_auto: boolean; face_fix: boolean; look_check: boolean; clip_check?: boolean; scene_check?: boolean; scene_check_redraw?: boolean; selfcheck_judge?: boolean; story_refs?: boolean; auto_character_voices?: boolean; voice_moods?: boolean; both_sides?: boolean; light_text_reader?: boolean; face_match?: boolean; look_tune?: boolean; learn_usuals?: boolean; best_model_auto?: boolean; picture_check?: boolean; story_keeper: boolean; auto_picture_model: boolean; split_people: boolean; people_two_pass: boolean; chat_pick4: boolean; extra_draws?: boolean; quick_test: boolean; fix_people: boolean; chat_pose: boolean; auto_negative: boolean; add_words: boolean; blank_bubbles: boolean; retry_people: boolean; job_switch: boolean; builder_model: string; online_checks: OnlineChecks; auto_update: boolean;
    sampling_mode: "model" | "mine"; no_repeat: NoRepeat; fast_replies: boolean }>) =>
    req<Settings>("PUT", "/api/settings", s),
  jobSwitchBack: () => req<{ switched: boolean }>("POST", "/api/jobswitch/back"),

  checkUpdate: (auto = false) => req<UpdateInfo>("GET", `/api/update${auto ? "?auto=true" : ""}`),
  applyUpdate: (force = false) => req<UpdateStatus>("POST", `/api/update${force ? "?force=true" : ""}`),
  busy: () => req<{ reasons: string[] }>("GET", "/api/busy"),
  changelog: (since = "", limit = 0) => req<{ current: string; versions: ChangeEntry[] }>("GET",
    `/api/changelog?since=${encodeURIComponent(since)}&limit=${limit}`),
  setClock: (offset_min: number) => req<{ offset_min: number }>("PUT", "/api/settings/clock", { offset_min }),
  updateStatus: () => req<UpdateStatus>("GET", "/api/update/status"),
  shutdown: (force = false) => req<{ ok: boolean }>("POST", `/api/shutdown${force ? "?force=true" : ""}`),

  characters: () => req<Character[]>("GET", "/api/characters"),
  createCharacter: (c: Omit<Character, "id">) => req<Character>("POST", "/api/characters", c),
  updateCharacter: (id: string, c: Omit<Character, "id">) => req<Character>("PUT", `/api/characters/${id}`, c),
  deleteCharacter: (id: string) => req("DELETE", `/api/characters/${id}`),
  searchTags: (q: string, kind?: "character" | "series" | "general") =>
    req<TagHit[]>("GET", `/api/tags/search?q=${encodeURIComponent(q)}${kind ? `&kind=${kind}` : ""}`),
  checkTags: (text: string) => req<{ tags: KnownChar[]; named: (KnownChar & { name: string })[] }>("GET", `/api/tags/check?text=${encodeURIComponent(text.slice(0, 3000))}`),
  taggerStatus: () => req<TaggerStatus>("GET", "/api/tagger"),
  taggerFetch: () => req<TaggerStatus>("POST", "/api/tagger/fetch"),
  describePicture: (p: { data?: string; image_id?: string; keep?: boolean }) =>
    req<PictureLook>("POST", "/api/characters/describe-picture", p),
  generateCharacter: (idea: string) => req<CharacterDraft>("POST", "/api/characters/generate", { idea }),
  importCharacter: (filename: string, data: string) =>
    req<Character & { lore: { title: string; keys: string[]; content: string }[] }>("POST", "/api/characters/import", { filename, data }),
  characterPicture: (id: string, p: { prompt?: string; model_id?: string | null; style?: string | null; batch?: number; new_seed?: boolean;
    outfit?: string; expression?: string }) =>
    req<ImageJob>("POST", `/api/characters/${id}/picture`, p),
  training: () => req<TrainOverview>("GET", "/api/training"),
  zimageTrainerInstall: () => req<ZimageTrainer>("POST", "/api/training/zimage/install"),
  sdxlTrainerInstall: () => req<SdxlTrainer>("POST", "/api/training/sdxl/install"),
  charTraining: (id: string) => req<TrainChar>("GET", `/api/characters/${id}/training`),
  trainCollect: (id: string, count: number, outfits: TrainOutfits = "same", model_id = "") =>
    req<TrainSession>("POST", `/api/characters/${id}/training/collect`, { count, outfits, model_id }),
  trainUpload: (id: string, data: string) => req<TrainSession & { tagged: boolean }>("POST", `/api/characters/${id}/training/upload`, { data }),
  trainCompare: (id: string) => req<TrainSession>("POST", `/api/characters/${id}/training/compare`),
  trainUseSave: (id: string, lora_id: string) => req<TrainSession>("POST", `/api/characters/${id}/training/use-save`, { lora_id }),
  trainPick: (id: string, image_ids: string[]) => req<TrainSession>("PUT", `/api/characters/${id}/training/pick`, { image_ids }),
  trainStart: (id: string, body: Partial<TrainSettings> & { trigger: string; base_model_id?: string }) =>
    req<TrainSession>("POST", `/api/characters/${id}/training/start`, body),
  trainCancel: (id: string) => req<TrainSession>("POST", `/api/characters/${id}/training/cancel`),
  trainDiscard: (id: string) => req<{ ok: boolean }>("DELETE", `/api/characters/${id}/training`),
  setTrained: (id: string, body: { strength?: number; off?: boolean; auto?: boolean }) => req<TrainChar>("PUT", `/api/characters/${id}/trained`, body),
  retrainFromBank: (id: string) => req<TrainChar & { message: string }>("POST", `/api/characters/${id}/look-bank/retrain`),
  forgetTrained: (id: string) => req<TrainChar>("DELETE", `/api/characters/${id}/trained`),
  lockLook: (id: string, image_id: string) => req<Character>("POST", `/api/characters/${id}/lock-look`, { image_id }),
  unlockLook: (id: string) => req<Character>("DELETE", `/api/characters/${id}/lock-look`),
  setGroup: (id: string, character_ids: string[]) => req<Conversation>("PUT", `/api/conversations/${id}/group`, { character_ids }),
  nextChapter: (id: string, title = "") =>
    req<{ conversation: Conversation; recap: ProjectNote | null; number: number }>("POST", `/api/conversations/${id}/next-chapter`, { title }),
  setPortrait: (id: string, image_id: string) => req<Character>("PUT", `/api/characters/${id}/portrait`, { image_id }),

  conversations: () => req<Conversation[]>("GET", "/api/conversations"),
  artifacts: () => req<ArtifactItem[]>("GET", "/api/artifacts"),
  conversation: (id: string) => req<Conversation>("GET", `/api/conversations/${id}`),
  createConversation: (character_id?: string | null, project_id?: string | null, incognito = false) =>
    req<Conversation>("POST", "/api/conversations", { character_id: character_id ?? null, project_id: project_id ?? null, incognito }),
  styles: () => req<StylesInfo>("GET", "/api/styles"),
  setDefaultStyle: (id: string) => req<StylesInfo>("PUT", "/api/styles", { default: id }),
  addStyle: (s: StyleIn) => req<StylesInfo & { made: string }>("POST", "/api/styles", s),
  editStyle: (id: string, s: StyleIn) => req<StylesInfo>("PUT", `/api/styles/${id}`, s),
  deleteStyle: (id: string) => req<StylesInfo>("DELETE", `/api/styles/${id}`),
  profile: () => req<{ work: string; prefs: string }>("GET", "/api/profile"),
  saveProfile: (p: { work?: string; prefs?: string }) => req<{ work: string; prefs: string }>("PUT", "/api/profile", p),
  patchConversation: (id: string, p: Partial<Pick<Conversation, "title" | "system_prompt" | "settings" | "pinned">> & { project_id?: string }) =>
    req<Conversation>("PATCH", `/api/conversations/${id}`, p),
  deleteConversation: (id: string) => req("DELETE", `/api/conversations/${id}`),
  // v0.90.1 the Trash: deleted chats wait a day before they're gone for good
  trash: () => req<{ hours: number; chats: { id: string; title: string; project_id?: string | null; updated_at: number; left_s: number }[] }>("GET", "/api/trash"),
  restoreChat: (id: string) => req("POST", `/api/trash/${id}/restore`),
  deleteForever: (id: string) => req("DELETE", `/api/trash/${id}`),
  emptyTrash: () => req<{ deleted: number }>("DELETE", "/api/trash"),
  deleteFrom: (cid: string, mid: string) => req<{ messages: Message[]; versions: Versions }>("DELETE", `/api/conversations/${cid}/messages/${mid}`),
  branchFrom: (cid: string, mid: string) => req<{ messages: Message[]; versions: Versions }>("POST", `/api/conversations/${cid}/messages/${mid}/branch`),
  switchVersion: (cid: string, vid: string) => req<{ messages: Message[]; versions: Versions }>("POST", `/api/conversations/${cid}/versions/${vid}`),
  search: (q: string) => req<SearchHit[]>("GET", `/api/search?q=${encodeURIComponent(q)}`),
  searchAll: (q: string) => req<AllHit[]>("GET", `/api/ask-all?q=${encodeURIComponent(q)}`),
  library: (kind = "", q = "", before = 0) => req<LibraryList>("GET",
    `/api/library?kind=${encodeURIComponent(kind)}&q=${encodeURIComponent(q)}${before ? `&before=${before}` : ""}`),
  facts: (cid: string) => req<FactsState>("GET", `/api/conversations/${cid}/facts`),
  suggestFacts: (cid: string) => req<FactsState & { facts: string[]; found: number }>("POST", `/api/conversations/${cid}/facts`),
  saveFacts: (cid: string, facts: string[], drop: string[] = []) => req<FactsState & { note: ProjectNote | null }>("POST", `/api/conversations/${cid}/facts/save`, { facts, drop }),
  setSavedFacts: (cid: string, facts: string[]) => req<FactsState>("PUT", `/api/conversations/${cid}/facts/saved`, { facts }),
  stats: (cid: string) => req<{ words_story: number; words_total: number }>("GET", `/api/conversations/${cid}/stats`),
  editor: () => req<EditorStatus>("GET", "/api/editor"),
  longClip: () => req<LongClipStatus>("GET", "/api/video/long"),
  installLongClip: () => req<LongClipStatus>("POST", "/api/video/long/install"),
  startLongClip: (body: { image_id: string; prompt: string; seconds: number }) => req<KitJob>("POST", "/api/video/long", body),
  longClipJobs: () => req<KitJob[]>("GET", "/api/video/long/jobs"),
  cancelLongClip: (id: string) => req<{ ok: boolean }>("POST", `/api/video/long/jobs/${id}/cancel`),
  soundClip: () => req<LongClipStatus>("GET", "/api/video/sound"),
  installSoundClip: () => req<LongClipStatus>("POST", "/api/video/sound/install"),
  startSoundClip: (body: { image_id: string; prompt: string; shots: string[] }) => req<KitJob>("POST", "/api/video/sound", body),
  soundClipJobs: () => req<KitJob[]>("GET", "/api/video/sound/jobs"),
  // v1.2.1 (batch 27, 11) Anima Turbo side-by-side trial
  anima: () => req<import("./components/AnimaTrial").AnimaStatus>("GET", "/api/anima"),
  installAnima: () => req<import("./components/AnimaTrial").AnimaStatus>("POST", "/api/anima/install"),
  startAnima: () => req<KitJob>("POST", "/api/anima/start"),
  animaJobs: () => req<KitJob[]>("GET", "/api/anima/jobs"),
  keepAnima: () => req<import("./components/AnimaTrial").AnimaStatus>("POST", "/api/anima/keep"),
  removeAnima: () => req<import("./components/AnimaTrial").AnimaStatus>("POST", "/api/anima/remove"),
  cancelSoundClip: (id: string) => req<{ ok: boolean }>("POST", `/api/video/sound/jobs/${id}/cancel`),
  installEditor: (engine = "qwen") => req<EditorStatus>("POST", `/api/editor/install?engine=${engine}`),
  startEdit: (body: { engine?: string; prompt: string; image_id?: string; refs?: string[]; character_ids?: string[]; shape?: string; seed?: number }) =>
    req<EditJob>("POST", "/api/editor/jobs", body),
  editJob: (id: string) => req<EditJob>("GET", `/api/editor/jobs/${id}`),
  cancelEdit: (id: string) => req<{ cancelled: boolean }>("POST", `/api/editor/jobs/${id}/cancel`),
  keeper: (cid: string) => req<KeeperSheet>("GET", `/api/conversations/${cid}/keeper`),
  saveKeeper: (cid: string, body: Partial<Pick<KeeperSheet, "on" | "people" | "events">>) => req<KeeperSheet>("PUT", `/api/conversations/${cid}/keeper`, body),
  storyMap: (cid: string) => req<StoryMap>("GET", `/api/conversations/${cid}/storymap`),
  readStory: (cid: string, body: { fresh?: boolean; world?: boolean }) => req<StoryMap>("POST", `/api/conversations/${cid}/storymap/read`, body),
  planWorld: (cid: string) => req<StoryMap>("POST", `/api/conversations/${cid}/storymap/world`),
  redrawWorld: (cid: string) => req<StoryMap>("POST", `/api/conversations/${cid}/storymap/redraw`),
  jumpPath: (cid: string, version: string) => req<StoryMap>("POST", `/api/conversations/${cid}/storymap/jump`, { version }),
  editStoryMap: (cid: string, body: { places?: MapPlace[]; style?: string }) => req<StoryMap>("PUT", `/api/conversations/${cid}/storymap`, body),
  updateKeeper: (cid: string) => req<KeeperSheet>("POST", `/api/conversations/${cid}/keeper/update`),
  editMessage: (cid: string, mid: string, content: string) =>
    req<{ messages: Message[] }>("PATCH", `/api/conversations/${cid}/messages/${mid}`, { content }),

  context: (cid: string) => req<ContextInfo>("GET", `/api/conversations/${cid}/context`),
  picturesStatus: () => req<{ on: boolean; model: { id: string; name: string } | null }>("GET", "/api/pictures/status"),
  keepLook: (cid: string, name: string) => req<Character>("POST", `/api/conversations/${cid}/looks/keep`, { name }),
  stopChat: (cid: string) => req<{ ok: boolean }>("POST", `/api/conversations/${cid}/stop`),
  chatPictures: (cid: string) => req<ChatPictures>("GET", `/api/conversations/${cid}/pictures`),
  drawThis: (cid: string, mid: string, prompt = "", index?: number, passage = "") =>
    req<ChatPicture>("POST", `/api/conversations/${cid}/messages/${mid}/draw`, { prompt, index, passage }),
  mentions: (q: string) => req<Mention[]>("GET", `/api/mentions?q=${encodeURIComponent(q)}`),
  saveNote: (cid: string, text: string) => req<{ saved: string; message: string }>("POST", `/api/conversations/${cid}/save-note`, { text }),
  explainSetting: (label: string, hint: string, value: string) =>
    req<{ text: string; by: string }>("POST", "/api/settings/explain", { label, hint, value }),
  redoPicture: (pid: string, opts?: { batch?: number; layout?: string; swap?: boolean }) =>
    req<ChatPicture>("POST", `/api/pictures/${pid}/redo`, opts || {}),
  choosePicture: (pid: string, image_id: string) => req<ChatPicture>("POST", `/api/pictures/${pid}/choose`, { image_id }),
  cancelPicture: (pid: string) => req<{ ok: boolean }>("POST", `/api/pictures/${pid}/cancel`),
  compact: (cid: string) => req<ContextInfo & { folded: number }>("POST", `/api/conversations/${cid}/compact`),
  saveSummary: (cid: string, summary: string) => req<ContextInfo>("PUT", `/api/conversations/${cid}/summary`, { summary }),
  summaryToProject: (cid: string) => req<ProjectNote>("POST", `/api/conversations/${cid}/summary-to-project`),

  projects: () => req<Project[]>("GET", "/api/projects"),
  project: (id: string) => req<Project>("GET", `/api/projects/${id}`),
  createProject: (p: ProjectIn) => req<Project>("POST", "/api/projects", p),
  patchProject: (id: string, p: ProjectIn) => req<Project>("PATCH", `/api/projects/${id}`, p),
  deleteProject: (id: string, deleteChats = false) => req("DELETE", `/api/projects/${id}?delete_chats=${deleteChats}`),
  addNote: (pid: string, n: Partial<Pick<ProjectNote, "title" | "content" | "enabled" | "keys">>) =>
    req<ProjectNote>("POST", `/api/projects/${pid}/notes`, n),
  patchNote: (pid: string, nid: string, n: Partial<Pick<ProjectNote, "title" | "content" | "enabled" | "keys">>) =>
    req<ProjectNote>("PATCH", `/api/projects/${pid}/notes/${nid}`, n),
  deleteNote: (pid: string, nid: string) => req("DELETE", `/api/projects/${pid}/notes/${nid}`),

  models: () => req<InstalledModel[]>("GET", "/api/models"),
  scanModels: () => req<{ added: number }>("POST", "/api/models/scan"),
  plan: (id: string, ctx: number) => req<LoadPlan>("GET", `/api/models/${id}/plan?ctx=${ctx}`),
  load: (id: string, ctx: number, gpu_layers?: number | null) =>
    req<LlmStatus>("POST", `/api/models/${id}/load`, { ctx, gpu_layers: gpu_layers ?? null }),
  unload: () => req<LlmStatus>("POST", "/api/models/unload"),
  deleteModel: (id: string) => req("DELETE", `/api/models/${id}`),
  updates: (auto = false) => req<Record<string, ModelUpdate>>("GET", `/api/models/updates${auto ? "?auto=true" : ""}`),

  hubSearch: (q: string, sort: string) =>
    req<HubResult[]>("GET", `/api/hub/search?q=${encodeURIComponent(q)}&sort=${sort}`),
  memoryLimit: () => req<MemoryLimit>("GET", "/api/memory-limit"),
  setMemoryLimit: (value_mb: number) => req<MemoryLimit>("PUT", "/api/memory-limit", { value_mb }),
  hubRepo: (repo: string) => req<HubRepo>("GET", `/api/hub/repo?repo=${encodeURIComponent(repo)}`),

  downloads: () => req<Download[]>("GET", "/api/downloads"),
  download: (repo: string, f: HubFile, vision?: HubVision | null) => req<Download>("POST", "/api/downloads",
    { repo, key: f.key, files: f.files, size_bytes: f.size_bytes + (vision?.size_bytes || 0),
      oids: vision ? { ...f.oids, [vision.path]: vision.oid } : f.oids, quant: f.quant, vision_file: vision?.path || "" }),
  you: () => req<AboutYou>("GET", "/api/you"),
  saveYou: (p: Partial<{ personas: Persona[]; persona_default: string; memory_on: boolean; quick_replies: QuickReply[];
    quick_on: AboutYou["quick_on"] }>) => req<AboutYou>("PUT", "/api/you", p).then((r) => { window.dispatchEvent(new Event("burrow-you-changed")); return r; }),
  addMemories: (texts: string[], from_chat = "") => req<AboutYou>("POST", "/api/you/memories", { texts, from_chat }),
  editMemory: (id: string, text: string) => req<AboutYou>("PUT", `/api/you/memories/${id}`, { text }),
  deleteMemory: (id: string) => req<AboutYou>("DELETE", `/api/you/memories/${id}`),
  forgetAll: () => req<AboutYou>("DELETE", "/api/you/memories"),
  suggestMemories: (cid: string) => req<{ suggestions: string[] }>("POST", `/api/conversations/${cid}/memories/suggest`),
  writeMyLine: (cid: string, hint = "") => req<{ text: string }>("POST", `/api/conversations/${cid}/write-my-line`, { hint }),
  tls: () => req<TlsStatus>("GET", "/api/tls"),
  compareScores: () => req<{ scores: CompareScore[] }>("GET", "/api/compare/scores"),
  vote: (winner: string, models: string[]) => req<{ scores: CompareScore[] }>("POST", "/api/compare/vote", { winner, models }),
  clearScores: () => req<{ scores: CompareScore[] }>("DELETE", "/api/compare/scores"),
  apps: () => req<AppsState>("GET", "/api/apps"),
  setApps: (body: { on?: boolean; new_key?: boolean }) => req<AppsState>("PUT", "/api/apps", body),
  manuscripts: () => req<Manuscript[]>("GET", "/api/writing"),
  manuscript: (id: string) => req<Manuscript>("GET", `/api/writing/${id}`),
  newManuscript: (body: { title?: string; text?: string; project_id?: string | null; from_chat?: string }) =>
    req<Manuscript>("POST", "/api/writing", body),
  saveManuscript: (id: string, body: { title?: string; text?: string; project_id?: string }) =>
    req<Manuscript>("PUT", `/api/writing/${id}`, body),
  deleteManuscript: (id: string) => req<{ ok: boolean }>("DELETE", `/api/writing/${id}`),
  addVision: (id: string) => req<{ ok: boolean; already?: boolean; job?: Download }>("POST", `/api/models/${id}/vision`),
  attach: (cid: string, name: string, data: string, mime: string) =>
    req<Attachment>("POST", `/api/conversations/${cid}/attachments`, { name, data, mime }),
  cancelDownload: (id: string) => req("POST", `/api/downloads/${id}/cancel`),
  clearDownload: (id: string) => req("DELETE", `/api/downloads/${id}`),
  retryDownload: (id: string) => req("POST", `/api/downloads/${id}/retry`),
  pauseDownload: (id: string) => req<Download>("POST", `/api/downloads/${id}/pause`),
  resumeDownload: (id: string) => req<Download>("POST", `/api/downloads/${id}/resume`),
  pauseAll: () => req<{ paused: number }>("POST", "/api/downloads/pause-all"),
  resumeAll: () => req<{ resumed: number }>("POST", "/api/downloads/resume-all"),
  cleanup: () => req<CleanupInfo>("GET", "/api/cleanup"),
  cleanFiles: (paths: string[]) => req<{ removed: number; freed_bytes: number }>("POST", "/api/cleanup", { paths }),
  lockStatus: () => req<LockStatus>("GET", "/api/lock/status"),
  unlock: (pin: string, remember: boolean) => req<{ ok: boolean }>("POST", "/api/lock/unlock", { pin, remember }),
  lockNow: () => req("POST", "/api/lock/lock"),
  setPin: (pin: string, current: string) => req<{ pin_set: boolean }>("PUT", "/api/lock/pin", { pin, current }),
  setBlur: (blur: boolean) => req<{ blur: boolean }>("PUT", "/api/lock/blur", { blur }),
  phone: () => req<PhoneStatus>("GET", "/api/phone"),
  setPhone: (on: boolean) => req<PhoneStatus>("PUT", "/api/phone", { on }),
  backupEstimate: () => req<BackupEstimate>("GET", "/api/backup/estimate"),
  backupFolder: () => req<PcFolder>("GET", "/api/backup/folder"),
  setBackupFolder: (path: string) => req<PcFolder>("PUT", "/api/backup/folder", { path }),
  backupFolderList: () => req<{ path: string; backups: PcBackup[] }>("GET", "/api/backup/folder/list"),
  backupToPcFolder: (name: string, pictures: boolean, trained: boolean) =>
    req<{ name: string; size_bytes: number; path: string }>("POST", "/api/backup/folder/save", { name, pictures, trained }),
  restoreFromPcFolder: (name: string) => req<RestoreResult>("POST", "/api/backup/folder/restore", { name }),
  diagnostics: (error: string, where: string) =>
    req<{ text: string }>("POST", "/api/diagnostics", { error, where, client_errors: recentErrors.slice(-10) }),
  freeMemory: () => req<FreeResult>("POST", "/api/memory/free"),
  modelSpeed: (id: string) => req<SpeedTest>("POST", `/api/models/${id}/speed-test`),
  favorite: (id: string, favorite: boolean) => req("PUT", `/api/models/${id}/favorite`, { favorite }),

  imageModels: () => req<ImageModel[]>("GET", "/api/image-models"),
  scanImageModels: () => req<{ added: number }>("POST", "/api/image-models/scan"),
  patchImageModel: (id: string, p: { family?: string; trained_words?: string[] }) =>
    req<ImageModel>("PATCH", `/api/image-models/${id}`, p),
  imageOptions: () => req<ImageOptions>("GET", "/api/image-options"),
  civitai: (q: string, kind: string, sort: string, base: string, cursor = "") =>
    req<{ items: CivitaiModel[]; next: string; site?: string }>("GET", `/api/image-hub/civitai?q=${encodeURIComponent(q)}&kind=${kind}&sort=${sort}&base=${encodeURIComponent(base)}&cursor=${encodeURIComponent(cursor)}`),
  hfImages: (q: string, kind: string, sort: string) =>
    req<HfImageResult[]>("GET", `/api/image-hub/hf?q=${encodeURIComponent(q)}&kind=${kind}&sort=${sort}`),
  hfImageRepo: (repo: string) => req<HfImageRepo>("GET", `/api/image-hub/hf/repo?repo=${encodeURIComponent(repo)}`),
  downloadCivitai: (m: CivitaiModel, v: CivitaiVersion, f: CivitaiFile) => req<Download>("POST", "/api/image-downloads",
    { source: "civitai", civitai_model: m.id, civitai_version: v.id, civitai_file: f.id }),
  downloadHfImage: (repo: string, f: HfImageFile) => req<Download>("POST", "/api/image-downloads",
    { source: "hf", repo, path: f.path, size_bytes: f.size_bytes, family: f.family, kind: f.kind, oid: f.oid }),
  downloadCivitaiModel: (civitai_model: number) => req<Download>("POST", "/api/image-downloads",
    { source: "civitai", civitai_model }),
  imageModelUpdates: (auto = false) => req<Record<string, ModelUpdate>>("GET", `/api/image-models/updates${auto ? "?auto=true" : ""}`),
  updateImageModel: (id: string) => req<Download>("POST", `/api/image-models/${id}/update`),
  updateChatModel: (id: string) => req<Download>("POST", `/api/models/${id}/update`),
  downloadHelpers: (keys: string[]) => req<Download[]>("POST", "/api/image-downloads/helpers", { keys }),

  startImage: (p: ImageParams) => req<ImageJob>("POST", "/api/images/jobs", p),
  strengthTest: (job: ImageParams, lora_id: string) =>
    req<{ lora_id: string; name: string; seed: number; jobs: { id: string; strength: number }[] }>("POST", "/api/images/strength-test", { job, lora_id }),
  imageJobs: () => req<ImageJob[]>("GET", "/api/images/jobs"),
  cancelImage: (id: string) => req("POST", `/api/images/jobs/${id}/cancel`),
  clearImageJob: (id: string) => req("DELETE", `/api/images/jobs/${id}`),
  gallery: (favorites = false, before?: number, character = "", q = "") =>
    req<GalleryImage[]>("GET", `/api/images?favorites=${favorites}${before ? `&before=${before}` : ""}&character=${encodeURIComponent(character)}&q=${encodeURIComponent(q)}`),
  redo: (id: string, body: { mode: "more" | "close" | "upscale" | "repaint"; mask?: string; fix?: "face" | "hands" | "custom"; extra?: string; batch?: number; denoise?: number }) =>
    req<ImageJob>("POST", `/api/images/${id}/redo`, body),
  promptHelper: (text: string, model_id?: string, style?: string | null, people?: string, character_ids?: string[]) =>
    req<{ prompt: string; kind: "tags" | "sentences"; by: "helper" | "chat" }>("POST", "/api/images/prompt-helper",
      { text, model_id, style, people: people || null, character_ids: character_ids || [] }),
  motionHelper: (text: string) => req<{ prompt: string; by: "helper" | "chat" }>("POST", "/api/video/prompt-helper", { text }),
  favoriteImage: (id: string, favorite: boolean) => req<GalleryImage>("PATCH", `/api/images/${id}`, { favorite }),
  deleteImage: (id: string) => req("DELETE", `/api/images/${id}`),
  bulkImages: (ids: string[], action: "delete" | "favorite" | "unfavorite" | "tag" | "untag", character_id = "") =>
    req<{ count: number }>("POST", "/api/images/bulk", { ids, action, character_id }),
  zipImages: async (ids: string[]): Promise<Blob> => {
    const r = await fetch("/api/images/zip", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ids }) });
    if (!r.ok) throw new ApiError("Couldn't make the download. Try fewer pictures.");
    return r.blob();
  },
  uploadStart: (data: string) => req<{ name: string }>("POST", "/api/images/upload", { data }),
  poses: (w: number, h: number) => req<{ presets: PosePreset[]; reader: { ready: boolean; downloading: boolean; done_mb: number; total_mb: number; error: string } }>("GET", `/api/poses?w=${w}&h=${h}`),
  readPose: (image: string) => req<{ people: PosePoint[][]; aspect: number; count: number }>("POST", "/api/poses/read", { image }),
  bubbles: (id: string) => req<BubbleInfo>("GET", `/api/images/${id}/bubbles`),
  letterPreview: async (id: string, letters: Letter[]): Promise<Blob> => {
    const r = await fetch(`/api/images/${id}/letter/preview`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ letters }) });
    if (!r.ok) throw new ApiError((await r.json().catch(() => ({}))).detail || `Error ${r.status}`);
    return r.blob();
  },
  letterSave: (id: string, letters: Letter[], chat_picture = "") =>
    req<GalleryImage>("POST", `/api/images/${id}/letter`, { letters, chat_picture }),
  videoEngines: () => req<VideoEngines>("GET", "/api/video/engines"),
  installVideo: (key: string) => req<{ started: number }>("POST", `/api/video/engines/${key}/install`),
  videoLoras: () => req<VideoLora[]>("GET", "/api/video/loras"),
  deleteVideoLora: (key: string) => req("DELETE", `/api/video/loras/${key}`),
  searchVideoLoras: (q: string, engine: string, cursor = "") =>
    req<{ items: CivitaiModel[]; next: string }>("GET", `/api/video/loras/search?q=${encodeURIComponent(q)}&engine=${engine}&cursor=${encodeURIComponent(cursor)}`),
  downloadVideoLora: (civitai_model: number, civitai_version: number) =>
    req<{ started: number }>("POST", "/api/video/loras/download", { civitai_model, civitai_version }),
  startVideo: (p: VideoParams) => req<VideoJob>("POST", "/api/video/jobs", p),
  videoJobs: () => req<VideoJob[]>("GET", "/api/video/jobs"),
  cancelVideo: (id: string) => req("POST", `/api/video/jobs/${id}/cancel`),
  clearVideoJob: (id: string) => req("DELETE", `/api/video/jobs/${id}`),
  clips: (image_id = "") => req<Clip[]>("GET", `/api/videos?image_id=${encodeURIComponent(image_id)}`),
  deleteClip: (id: string) => req("DELETE", `/api/videos/${id}`),
  favoriteClip: (id: string, favorite: boolean) => req<Clip>("PATCH", `/api/videos/${id}`, { favorite }),
  clipHd: (id: string) => req<VideoJob>("POST", `/api/videos/${id}/hd`),
  galleryAsStart: (id: string) => req<{ name: string }>("POST", `/api/images/${id}/as-start`),
  stopImageEngine: () => req("POST", "/api/images/stop-engine"),
  storage: () => req<StorageInfo>("GET", "/api/storage"),
  breakdown: () => req<Breakdown>("GET", "/api/storage/breakdown"),
  cleanSafe: (keys: string[]) => req<{ freed: Record<string, number>; freed_bytes: number; problems: string[] }>("POST", "/api/storage/clean-safe", { keys }),
  yours: () => req<Yours>("GET", "/api/storage/yours"),
  cleanYours: (b: { model_ids: string[]; image_ids: string[]; file_keys: string[] }) =>
    req<{ removed: number; freed_bytes: number; skipped: string[] }>("POST", "/api/storage/clean-yours", { ...b, confirm: "delete" }),
  speedTest: (key: string) => req<SpeedResult>("POST", `/api/storage/${key}/speed-test`),
  prepareImages: (model_id?: string) => req<{ engine: string; preload: boolean }>("POST", "/api/images/prepare", { model_id }),
};

export const imageUrl = (id: string) => `/api/images/${id}/file`;
/** A small copy for grids and lists (the full picture is several MB). */
export const thumbUrl = (id: string) => `/api/images/${id}/thumb`;
export const portraitUrl = (c: Pick<Character, "id" | "portrait">) => `/api/characters/${c.id}/portrait?v=${c.portrait}`;
export const inputUrl = (name: string) => `/api/images/input/${name}`;

export type ChatEvent =
  | { type: "user"; message: Message }
  | { type: "speaker"; id: string; name: string; avatar: string }
  | { type: "content"; text: string }
  | { type: "replace"; text: string }
  | { type: "reasoning"; text: string }
  | { type: "timings"; timings: Record<string, number> }
  | { type: "done"; message: Message | null; truncated?: boolean }
  | { type: "status"; text: string }
  | { type: "step"; id: string; text: string; state: "active" | "done" | "error" }
  | { type: "pictures"; items: ChatPicture[] }
  | { type: "error"; detail: string };

/** Stream a chat reply. Call the returned abort() to stop early. */
export function streamChat(cid: string, body: { content?: string; regenerate?: boolean; cont?: boolean; speaker?: string | null; nudge?: boolean; attachments?: string[]; research?: boolean; browser?: boolean; retry?: string; feedback?: string },
  onEvent: (e: ChatEvent) => void): { done: Promise<void>; abort: () => void } {
  return streamPost(`/api/conversations/${cid}/chat`, body, onEvent as (e: { type: string; detail?: string }) => void);
}

/** POST and read the server's event stream (each event a JSON object). */
export function streamPost<E extends { type: string }>(path: string, body: unknown,
  onEvent: (e: E | { type: "error"; detail: string }) => void): { done: Promise<void>; abort: () => void } {
  const ctrl = new AbortController();
  const done = (async () => {
    const r = await fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: ctrl.signal,
    });
    if (!r.ok || !r.body) {
      let detail = `Error ${r.status}`;
      try { detail = (await r.json()).detail ?? detail; } catch { /* ignore */ }
      onEvent({ type: "error", detail });
      return;
    }
    const reader = r.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i: number;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const chunk = buf.slice(0, i);
        buf = buf.slice(i + 2);
        for (const line of chunk.split("\n")) {
          if (line.startsWith("data:")) {
            try { onEvent(JSON.parse(line.slice(5))); } catch { /* ignore */ }
          }
        }
      }
    }
  })().catch((e) => {
    if (e?.name !== "AbortError") onEvent({ type: "error", detail: "Lost connection to Burrow." });
  });
  return { done, abort: () => ctrl.abort() };
}

export type TlsStatus = { running: boolean; port: number; hosts: string[]; fingerprint: string; error: string };
export type CompareScore = { id: string; name: string; wins: number; losses: number; ties: number; games: number; rate: number };
export type AppsState = { on: boolean; key: string; path: string };
export type CompareEvent = { type: "step"; slot: number; text: string } | { type: "content"; slot: number; text: string }
  | { type: "speed"; slot: number; tps: number } | { type: "slot_done"; slot: number }
  | { type: "done"; models: { id: string; name: string }[] } | { type: "error"; detail: string };

/** Send one message to two models, one after the other (streams both replies). */
export function streamCompare(body: { models: string[]; message: string; character_id?: string; system?: string; blind: boolean; ctx: number },
  onEvent: (e: CompareEvent) => void) {
  return streamPost<CompareEvent>("/api/compare", body, onEvent);
}

export type Manuscript = { id: string; title: string; text?: string; preview?: string; project_id: string | null;
  created_at: number; updated_at: number; words: number };
export type WriteAction = "rewrite" | "expand" | "shorten" | "polish" | "dialogue" | "continue" | "custom";
export type WriteEvent = { type: "content"; text: string } | { type: "step"; text: string } | { type: "done" } | { type: "error"; detail: string };

/** Ask the AI to help with a passage of a manuscript (streams its suggestion). */
export function streamAssist(id: string, body: { action: WriteAction; text: string; start: number; end: number; instruction?: string },
  onEvent: (e: WriteEvent) => void) {
  return streamPost<WriteEvent>(`/api/writing/${id}/assist`, body, onEvent);
}

export const fmtBytes = (b: number) => {
  if (b >= 1024 ** 3) return `${(b / 1024 ** 3).toFixed(1)} GB`;
  if (b >= 1024 ** 2) return `${(b / 1024 ** 2).toFixed(0)} MB`;
  return `${Math.max(b / 1024, 0).toFixed(0)} KB`;
};
export const fmtGB = (mb: number) => `${(mb / 1024).toFixed(1)} GB`;
export const fmtNum = (n: number) => n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${(n / 1e3).toFixed(1)}k` : `${n}`;

/** Rough token count, same rule as the server (about 3 characters per token). */
export const approxTokens = (text: string) => (text ? Math.floor(text.length / 3) + 4 : 0);
export const fmtAgo = (t: number) => {
  const s = Date.now() / 1000 - t;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 86400 * 7) return `${Math.floor(s / 86400)} d ago`;
  return new Date(t * 1000).toLocaleDateString();
};
export const exportUrl = (kind: "conversations" | "projects", id: string, format: "md" | "txt" | "html" | "epub", mode: "story" | "chat") =>
  `/api/${kind}/${id}/export?format=${format}&mode=${mode}`;

/** A project from a .zip (sent as the raw request body). */
export async function uploadCodeZip(file: File): Promise<{ project: CodeProject; files: number }> {
  let r: Response;
  const name = file.name.replace(/\.zip$/i, "").slice(0, 80) || "Uploaded project";
  try { r = await fetch(`/api/code/projects/upload?name=${encodeURIComponent(name)}`, { method: "POST", headers: { "Content-Type": "application/zip" }, body: file }); }
  catch { throw new ApiError("Can't reach Burrow. Is it still running?"); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new ApiError(typeof data.detail === "string" ? data.detail : `Error ${r.status}`);
  return data;
}

// ---------- v0.33.0: the desktop app ----------
export type EngineJob = { state: "idle" | "working" | "done" | "error"; step: string; done_mb: number; total_mb: number;
  error: string; label: string; about_gb: number };
export type DesktopStatus = { desktop: boolean; windows: boolean; setup_done: boolean;
  folders: { data: string; models: string; pictures: string; files: string }; chosen: Record<string, string>;
  engines: { chat: EngineJob; pictures: EngineJob }; docker: { found: boolean; running: boolean; note?: string };
  import: EngineJob; restart_needed: boolean;
  // v0.54.0: one Burrow for every Windows account on this PC
  sharing?: { on: boolean; folder: string; others_open: string[]; can_share: boolean;
    moved_in?: { engines?: { moved: string[]; duplicates: string[] }; models?: { moved: number; duplicates: number; freed_mb: number };
      old_copy?: string } } };
export const desktopApi = {
  status: () => req<DesktopStatus>("GET", "/api/desktop"),
  folders: (f: Partial<DesktopStatus["folders"]>) => req<DesktopStatus>("PUT", "/api/desktop/folders", f),
  engine: (name: "chat" | "pictures") => req<DesktopStatus>("POST", `/api/desktop/engines/${name}`),
  bringFromDocker: () => req<DesktopStatus>("POST", "/api/desktop/import"),
  finish: () => req<DesktopStatus>("POST", "/api/desktop/finish"),
  restart: () => req<{ ok: boolean }>("POST", "/api/desktop/restart"),
  setupAgain: () => req<DesktopStatus>("POST", "/api/desktop/setup-again"),
  shareWithEveryone: () => req<{ ok: boolean }>("POST", "/api/desktop/share"),
};
/** The folder picker of the desktop app's window ("" when cancelled, null outside the desktop app). */
export async function pickFolder(start = ""): Promise<string | null> {
  const w = window as unknown as { pywebview?: { api?: { pick_folder?: (s: string) => Promise<string> } } };
  const fn = w.pywebview?.api?.pick_folder;
  return fn ? await fn(start) : null;
}
