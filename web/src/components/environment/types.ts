import type { RuntimeSettings } from "../../lib/types";

export interface RuntimeDraft {
  llm_provider: "openai" | "anthropic" | "gemini";
  llm_base_url: string;
  llm_api_key: string;
  clear_llm_api_key: boolean;
  llm_model: string;
  llm_reasoning_effort: "off" | "low" | "medium" | "high";
  llm_max_tokens: number;

  hf_endpoint: string;
  hf_home: string;
  zh_tts_model: string;
  zh_tts_revision: string;
  en_tts_model: string;
  en_tts_revision: string;
  aligner_model: string;
  zh_ref_audio: string;
  zh_ref_text: string;

  tts_provider: "mlx" | "volc" | "openai" | "edge" | "http";
  tts_base_url: string;
  tts_api_key: string;
  clear_tts_api_key: boolean;
  tts_model: string;
  tts_zh_voice: string;
  tts_en_voice: string;
  tts_edge_zh_voice: string;
  tts_edge_en_voice: string;
  volc_tts_api_key: string;
  clear_volc_tts_api_key: boolean;
  volc_tts_resource_id: string;
  volc_tts_endpoint: string;
  tts_volc_zh_voice: string;
  tts_volc_en_voice: string;
  tts_volc_speech_rate: number;
  tts_volc_context: string;

  output_dir: string;
  cache_dir: string;
  sources_config: string;
  channels_config: string;
  ffmpeg_bin: string;
  ffprobe_bin: string;
  biliup_bin: string;
  biliup_cookies: string;
  ui_host: string;
  ui_port: number;
  allowed_hosts: string;

  youtube_client_id: string;
  youtube_client_secret: string;
  clear_youtube_client_secret: boolean;
  youtube_redirect_uri: string;

  video_encoder: "auto" | "videotoolbox" | "libx264";
  vt_quality: number;
  capture_skip_hosts: string;
  capture_timeout_ms: number;
  worker_idle_seconds: number;
  task_timeout_seconds: number;

  http_proxy: string;
  https_proxy: string;
  no_proxy: string;
  x_provider: "auto" | "official" | "twitterapi-io";
  x_bearer_token: string;
  clear_x_bearer_token: boolean;
  twitterapi_io_key: string;
  clear_twitterapi_io_key: boolean;
  x_accounts: string;
  github_token: string;
  clear_github_token: boolean;
  openrouter_api_key: string;
  clear_openrouter_api_key: boolean;
  artificial_analysis_api_key: string;
  clear_artificial_analysis_api_key: boolean;
}

export function runtimeToDraft(rt: RuntimeSettings): RuntimeDraft {
  return {
    llm_provider: rt.llm_provider || "openai",
    llm_base_url: rt.llm_base_url || rt.magpie_base_url || "https://api.openai.com/v1",
    llm_api_key: "",
    clear_llm_api_key: false,
    llm_model: rt.llm_model || rt.magpie_model || "",
    llm_reasoning_effort: rt.llm_reasoning_effort || rt.magpie_reasoning_effort || "off",
    llm_max_tokens: Number(rt.llm_max_tokens ?? 4096),

    hf_endpoint: rt.hf_endpoint || "",
    hf_home: rt.hf_home || "",
    zh_tts_model: rt.zh_tts_model || "",
    zh_tts_revision: rt.zh_tts_revision || "",
    en_tts_model: rt.en_tts_model || "",
    en_tts_revision: rt.en_tts_revision || "",
    aligner_model: rt.aligner_model || "",
    zh_ref_audio: rt.zh_ref_audio || "",
    zh_ref_text: rt.zh_ref_text || "",

    tts_provider: rt.tts_provider || "mlx",
    tts_base_url: rt.tts_base_url || "",
    tts_api_key: "",
    clear_tts_api_key: false,
    tts_model: rt.tts_model || "tts-1",
    tts_zh_voice: rt.tts_zh_voice || "nova",
    tts_en_voice: rt.tts_en_voice || "alloy",
    tts_edge_zh_voice: rt.tts_edge_zh_voice || "zh-CN-XiaoxiaoNeural",
    tts_edge_en_voice: rt.tts_edge_en_voice || "en-US-AndrewNeural",
    volc_tts_api_key: "",
    clear_volc_tts_api_key: false,
    volc_tts_resource_id: rt.volc_tts_resource_id || "seed-tts-2.0",
    volc_tts_endpoint: rt.volc_tts_endpoint || "",
    tts_volc_zh_voice: rt.tts_volc_zh_voice || "zh_female_tianmeixiaoyuan_uranus_bigtts",
    tts_volc_en_voice: rt.tts_volc_en_voice || "zh_female_vv_uranus_bigtts",
    tts_volc_speech_rate: Number(rt.tts_volc_speech_rate ?? 0),
    tts_volc_context: rt.tts_volc_context || "",

    output_dir: rt.output_dir || "",
    cache_dir: rt.cache_dir || "",
    sources_config: rt.sources_config || "",
    channels_config: rt.channels_config || "",
    ffmpeg_bin: rt.ffmpeg_bin || "",
    ffprobe_bin: rt.ffprobe_bin || "",
    biliup_bin: rt.biliup_bin || "",
    biliup_cookies: rt.biliup_cookies || "",
    ui_host: rt.ui_host || "",
    ui_port: Number(rt.ui_port ?? 8740),
    allowed_hosts: rt.allowed_hosts || "",

    youtube_client_id: rt.youtube_client_id || "",
    youtube_client_secret: "",
    clear_youtube_client_secret: false,
    youtube_redirect_uri: rt.youtube_redirect_uri || "",

    video_encoder: rt.video_encoder || "auto",
    vt_quality: Number(rt.vt_quality ?? 76),
    capture_skip_hosts: rt.capture_skip_hosts || "",
    capture_timeout_ms: Number(rt.capture_timeout_ms ?? 12000),
    worker_idle_seconds: Number(rt.worker_idle_seconds ?? 240),
    task_timeout_seconds: Number(rt.task_timeout_seconds ?? 1800),

    http_proxy: rt.http_proxy || "",
    https_proxy: rt.https_proxy || "",
    no_proxy: rt.no_proxy || "",
    x_provider: rt.x_provider || "auto",
    x_bearer_token: "",
    clear_x_bearer_token: false,
    twitterapi_io_key: "",
    clear_twitterapi_io_key: false,
    x_accounts: rt.x_accounts || "",
    github_token: "",
    clear_github_token: false,
    openrouter_api_key: "",
    clear_openrouter_api_key: false,
    artificial_analysis_api_key: "",
    clear_artificial_analysis_api_key: false,
  };
}
