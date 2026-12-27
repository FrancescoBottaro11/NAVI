export type Waste = { t_day: number; usd_day: number; usd_year: number; t_year: number; co2_t_year: number; usd_day_low?: number; usd_day_high?: number };
export type Health = "ok" | "warning" | "alarm" | "data" | "no_data";
export type Cii = { rating: string; attained: number; required: number; ratio: number };
export type Vessel = {
  id: string; name: string; type: string; year: number | null; dwt: number | null; route_name: string; route?: [number, number][]; progress?: number; speed_knots: number | null; fuel: string; fuel_name: string;
  chief_engineer: string; is_demo: boolean; engine: string; power_kw: number; health: Health; load: number | null; sfoc: number | null; sfoc_expected: number | null; excess_g: number | null; reliable: boolean;
  waste: Waste; waste_engine: Waste; waste_hull: Waste; fuel_t_day: number; cost_per_tonne: number; last_measurement: string | null;
  problems: { id: string; name: string; severity: string; g_kwh: number }[]; cii: Cii | null; cii_note?: string | null;
};
export type Totals = { vessels: number; waste: Waste; fuel_t_day: number; problems: number; saving_usd_day: number; saving_provisional_usd_day?: number; saving_usd_so_far: number; attributed_usd_day: number; unexplained_usd_day: number };
export type Evidence = { key: string; name: string; delta: number; unit: string; weight: number };
export type Diagnosis = {
  id: string; vessel_id: string; vessel: string; fault: string; name: string; cylinder: number | null; family: string; match: string; confidence: number; severity: string; status: string; g_kwh: number; cost: Waste; plain: string; why_fuel: string;
  check: string; remedy: string; location: string; duration: string; urgency: string; adjustable: boolean; evidence: Evidence[]; note: string; opened_at: string; closed_at: string | null; interventions: unknown[];
};
export type Lever = { key: string; name: string; unit: string; min: number; max: number; step: number; explanation: string; location: string; current: number; panel: [number, number] };
export type Measurement = { id: string; vessel_id: string; taken_at: string; source: string; file_name: string | null; load: number; power_kw: number; sfoc: number | null; excess_g: number; reliable: boolean; warnings: string[]; ambient: { name: string; value: number; unit: string }[]; flagged: boolean; flag_reason: string | null; iso: Record<string, number>; deviations: Record<string, number>; values: Record<string, number>; adjustments: Record<string, number> };
export type Quantity = { key: string; name: string; unit: string; delta_unit: string; decimals: number; raw: number; iso: number; expected: number | null; delta: number | null; delta_decimals: number; status: string; explanation: string };
export type Cylinder = { n: number } & Record<string, number | string | null>;
export type SavingItem = { id: string; vessel_id: string; vessel: string; description: string; source: string; g_kwh: number; t_day: number; usd_day: number; since: string; t_so_far: number; usd_so_far: number; simulated: boolean; status: string; ci_95: number | null; n_before: number | null; n_after: number | null };
export type Savings = { items: SavingItem[]; usd_day: number; provisional_usd_day?: number; usd_so_far: number; t_so_far: number };
export type VesselDetail = Vessel & {
  notes: string; aux_fuel_pct: number; lng_cycle: string; eu_share: number; sea_days_per_year: number;
  engine_card: { maker: string; model: string; cylinders: number; bore_mm: number | null; stroke_mm: number | null; mcr_kw: number; mcr_rpm: number; control: string; tc_model: string; tc_count: number; firing_order: number[]; limits: Record<string, any> }; // eslint-disable-line @typescript-eslint/no-explicit-any
  levers: Lever[]; measurement: Measurement | null; quantities: Quantity[]; cylinders: Cylinder[]; rpm: number | null; explained_g: number; diagnoses: Diagnosis[]; closed_diagnoses: Diagnosis[]; savings: Savings; slip_pct: number | null;
};
export type Trend = { vessel_id: string; vessel: string; key: string; name: string; unit: string; decimals: number; reference: number | null; relative: boolean; points: { at: string; value: number; load?: number; reliable?: boolean }[] };
export type Curve = { vessel_id: string; vessel: string; key: string; name: string; unit: string; decimals: number; line: { load: number; value: number }[]; measurements: { load: number; value: number; at: string; latest: boolean }[] };
export type Intervention = { id: string; vessel_id: string; vessel: string; diagnosis_id: string | null; title: string; description: string; priority: string; location: string; due_date: string | null; overdue: boolean; status: "todo" | "in_progress" | "done"; saving_usd_day: number | null; version: number; created_at: string; completed_at: string | null };
export type Constraint = { key: string; name: string; unit: string; limit: number; before: number; after: number; ok?: boolean; ci_low?: number; ci_high?: number; source?: string };
export type Chart = { axes: string[]; x: number[]; y?: number[]; sfoc: number[][] | number[]; confidence: number[][] | number[]; uncertainty?: number[][] | number[]; mode: string; advice_confidence?: number; warnings: string[]; prior_dominated?: boolean; measurements_used?: number; next_trial?: NextTrial | null; verification?: { status: string } };
export type NextTrial = { number: number; moves: (Omit<Lever, "min" | "max" | "step" | "explanation" | "current"> & { from: number; to: number })[]; expected_sfoc_delta: number; uncertainty_95: number; information_gain: number; safety: number };
export type Optimization = {
  id: string; vessel_id: string; vessel: string; load: number; status: string; baseline: Record<string, number>; recommended: Record<string, number>; adjustments: (Lever & { from: number; to: number })[]; changes: boolean;
  trials: { x: Record<string, number>; sfoc: number; ok: boolean; kind: string; expected: number | null }[]; constraints: Constraint[]; chart: Chart | null; saving_g_kwh: number; uncertainty_g_kwh: number; saving: Waste; verified_saving_g_kwh: number | null;
  simulated: boolean; created_at: string; applied_at: string | null; verified_at: string | null; steps?: string[]; trial_steps?: string[]; latest?: boolean;
};
export type Simulation = { vessel_id: string; vessel: string; load: number; from: Record<string, number>; to: Record<string, number>; delta_g_kwh: number; constraints: Constraint[]; within_limits: boolean; uncertainty_g_kwh: number; cost?: Waste };
export type TodayItem = { type: string; vessel_id?: string | null; vessel?: string | null; text: string; value?: string; usd_day?: number; severity?: string; question?: string; chat_id?: string | null };
export type Today = { items: TodayItem[]; more: number; totals: Totals };
export type Action = { action_id: string; kind: string; title: string; label: string; details: { name: string; value: string }[]; status: string; undoable: boolean; outcome: string | null; vessel_id: string | null; ref_type: string | null; ref_id: string | null; areas: string[]; created_at?: string };
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Card = { type: string; data: any };
export type Attachment = { id: string; file_name?: string; measurements?: number };
export type Message = { id: string; role: "user" | "navi"; text: string; created_at: string; sources: { label: string; href: string | null }[]; cards: Card[]; actions: Action[]; followups: string[]; attachments: Attachment[]; from_page: unknown; outcomes: unknown[] };
export type ChatSummary = { id: string; title: string; is_main: boolean; updated_at: string; preview: string | null };
export type MeasurementFile = { id: string; file_name: string; source: string; status: string; outcome: string | null; created_at: string; measurements: number; kind: "engine" | "noon"; noon_reports: number; columns: { column: string; as: string; cylinder: number | null }[]; ignored: string[]; notes: string[]; vessel_id: string | null; vessel: string | null };
export type AppStatus = { mode: string; model: string; ready: boolean; name: string; last_file: string | null; inbox: string; to_confirm: number };
export type VesselMessage = { id: string; status?: string; sent_at?: string | null; created_at?: string; vessel: string; recipient: string; subject: string; text: string };
export type PageContext = { page: string; vessel_id?: string | null };
