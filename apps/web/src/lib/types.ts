export type Version = { id: string; number: number; status: string; label: string; is_demo: boolean; published_at?: string | null; course_id?: string };
export type Course = { id: string; code: string; title: string; credits: number | null; ltps: string | null; weeks: number | null; language: string; discipline: string; settings?: Record<string, unknown>; versions: Version[] };
export type Job = { id: string; kind: string; status: string; attempts: number; result: Record<string, unknown>; error: string | null; finished_at: string | null };
export type Page = { page_no: number; text: string; corrected_text: string | null; method: string; flags: string[]; tables: string[][][] };
export type Source = { id: string; kind: string; filename: string; size_bytes: number; rights: string; status: string; flags: string[]; version_no: number; reused_from: string | null; created_at: string; pages?: Page[]; job?: Job };
export type KNode = { id: string; kind: string; name: string; name_te?: string | null; parent: string | null; position: number; attrs: Record<string, unknown> & { pending?: string[]; inferred?: string[]; sources?: { page: number; excerpt: string }[]; co?: string; btl?: number; week?: number; module?: number } };
export type KEdge = { source_id: string; target_id: string; type: string; min_btl: number | null; evidence: string; status: string };
