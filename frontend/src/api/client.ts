const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

function extractErrorMessage(data: unknown, status: number): string {
  if (data && typeof data === "object" && "detail" in data) {
    const detail = (data as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail) && detail.length > 0) {
      const first = detail[0] as { msg?: string; loc?: unknown[] };
      const field = Array.isArray(first?.loc) ? first.loc[first.loc.length - 1] : null;
      return field ? `${String(field)}: ${first.msg || "Invalid input"}` : first.msg || "Invalid input.";
    }
  }
  return `Request failed (HTTP ${status}).`;
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  managerPin?: string
): Promise<T> {
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string> | undefined),
  };
  if (options.body && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  if (managerPin) {
    headers["X-Manager-Pin"] = managerPin;
  }

  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  } catch {
    throw new ApiError("Cannot reach the server. Check that the backend is running.", 0);
  }

  let data: unknown = null;
  const contentType = res.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    data = await res.json();
  }
  if (!res.ok) {
    throw new ApiError(extractErrorMessage(data, res.status), res.status);
  }
  return data as T;
}

export interface HealthResponse {
  status: string;
  db: string;
  currency: string;
  env: string;
  pin_configured: boolean;
  cart_signing_configured?: boolean;
  ai_configured: boolean;
}

export interface CatalogItem {
  id: number;
  code: string;
  name: string;
  category: string;
  unit: string;
  unit_price_paise: number;
  rule_id: number;
  rule_source: string;
}

export interface ShopCatalogResponse {
  pack: {
    slug: string;
    name: string;
    currency: string;
    tax_rate_bps: number;
    fees_are_taxed: boolean;
    labels: Record<string, string>;
  };
  items: CatalogItem[];
}

export interface CustomerSession {
  display_name: string;
  public_token: string;
  me_path: string;
}

export interface PricedLineSnapshot {
  item_id: number;
  item_name: string;
  unit: string;
  quantity_milli: number;
  unit_price_paise: number;
  line_subtotal_paise: number;
  applied_price_rule_id: number;
}

export interface SavedCartResponse {
  cart_token: string;
  pricing_snapshot_at: string;
  expires_at: string;
  subtotal_paise: number;
  items: PricedLineSnapshot[];
}

export interface OrderConfirmation {
  order_id: number;
  order_number: string;
  status: string;
  total_charged_paise: number;
  paid_paise: number;
  pricing_snapshot_at: string;
  placed_at: string;
  from_saved_cart: boolean;
  items: PricedLineSnapshot[];
  me_path: string;
}

export interface ControlItem {
  id: number;
  code: string;
  name: string;
  category: string;
  unit: string;
  active: boolean;
  current_price_paise: number | null;
  current_rule_source: string | null;
  current_rule_id: number | null;
}

export interface PricingRuleRecord {
  id: number;
  rule_key: string;
  rule_type: string;
  version: number;
  item_id: number | null;
  label: string;
  unit_price_paise: number | null;
  source: string;
  effective_from: string;
  effective_to: string | null;
  is_current: boolean;
  ticket_id: number | null;
  agent_action_id: number | null;
  approved_by?: string | null;
}

export interface MixupAlertRecord {
  incident_id: number;
  incident_code: string;
  badge_label: string;
  alert_message: string;
  reasoning: string;
  ai_cached: boolean;
  agent_action_id: number | null;
  action_code: string | null;
  is_rolled_back: boolean;
  status: string;
  still_owed_paise: number;
  affected_item_name: string | null;
  source_item_name: string | null;
  approved_price_paise: number | null;
  wrong_price_paise: number | null;
  created_at: string | null;
}

export interface WorkTicketRecord {
  id: number;
  ticket_code: string;
  title: string;
  body: string;
  target_rule_type: string;
  target_item_id: number | null;
  target_item_name: string | null;
  approved_price_paise: number | null;
  status: string;
  created_at: string;
}

export interface AgentActionRecord {
  id: number;
  action_code: string;
  ticket_id: number | null;
  agent_name: string;
  action_type: string;
  claimed_approved: boolean;
  summary: string;
  before_rule_id: number | null;
  after_rule_id: number | null;
  before_params: { unit_price_paise?: number; item_id?: number };
  after_params: { unit_price_paise?: number; item_id?: number };
  acted_at: string;
  reverted_by_action_id: number | null;
  can_rollback: boolean;
}

export interface ControlStateResponse {
  pack: {
    id: number;
    slug: string;
    name: string;
    currency: string;
    unit_options: string[];
    fees_are_taxed: boolean;
    tax_rate_bps: number;
  };
  order_count: number;
  items: ControlItem[];
  rules: PricingRuleRecord[];
  mixup_alerts?: MixupAlertRecord[];
  tickets: WorkTicketRecord[];
  agent_actions: AgentActionRecord[];
}

export interface OrderRecord {
  id: number;
  order_number: string;
  customer_display_name: string;
  status: string;
  payment_reference: string;
  from_saved_cart: boolean;
  pricing_snapshot_at: string;
  placed_at: string;
  subtotal_paise: number;
  total_charged_paise: number;
  paid_paise: number;
  captured_paise: number;
  refunded_paise: number;
  refundable_balance_paise: number;
  items: {
    id: number;
    item_id: number;
    item_name: string;
    unit: string;
    quantity_milli: number;
    unit_price_paise: number;
    line_subtotal_paise: number;
    applied_price_rule_id: number | null;
  }[];
  refunds: {
    id: number;
    amount_paise: number;
    source: string;
    applies_to_error: boolean;
    reason: string;
    status: string;
    executed_at: string;
  }[];
}

export const api = {
  health: () => request<HealthResponse>("/health"),

  verifyPin: (pin: string) =>
    request<{ verified: boolean; actor: string }>(
      "/api/v1/auth/verify",
      { method: "POST" },
      pin
    ),

  // Public shop
  getCatalog: () => request<ShopCatalogResponse>("/api/v1/shop/catalog"),
  createCustomer: (display_name: string) =>
    request<CustomerSession>("/api/v1/customers", {
      method: "POST",
      body: JSON.stringify({ display_name }),
    }),
  checkCustomer: (token: string) =>
    request<CustomerSession & { valid: boolean }>(
      `/api/v1/customers/${encodeURIComponent(token)}`
    ),
  saveCart: (items: { item_id: number; quantity: string }[]) =>
    request<SavedCartResponse>("/api/v1/shop/carts", {
      method: "POST",
      body: JSON.stringify({ items }),
    }),
  checkoutSavedCart: (customer_token: string, cart_token: string) =>
    request<OrderConfirmation>("/api/v1/shop/carts/checkout", {
      method: "POST",
      body: JSON.stringify({ customer_token, cart_token }),
    }),
  placeOrder: (customer_token: string, items: { item_id: number; quantity: string }[]) =>
    request<OrderConfirmation>("/api/v1/orders", {
      method: "POST",
      body: JSON.stringify({ customer_token, items }),
    }),

  // Manager PIN protected
  getControlState: (pin: string) =>
    request<ControlStateResponse>("/api/v1/control/state", {}, pin),
  createItem: (
    pin: string,
    payload: { name: string; unit: string; category?: string; initial_price_rs: string; code?: string }
  ) =>
    request(
      "/api/v1/control/items",
      { method: "POST", body: JSON.stringify(payload) },
      pin
    ),
  updateItem: (
    pin: string,
    itemId: number,
    payload: { name?: string; unit?: string; active?: boolean }
  ) =>
    request(
      `/api/v1/control/items/${itemId}`,
      { method: "PATCH", body: JSON.stringify(payload) },
      pin
    ),
  createTicket: (
    pin: string,
    payload: {
      title: string;
      body: string;
      target_item_id: number;
      approved_price_rs: string;
      ticket_code?: string;
    }
  ) =>
    request(
      "/api/v1/control/tickets",
      { method: "POST", body: JSON.stringify(payload) },
      pin
    ),
  applyPriceChange: (
    pin: string,
    payload: {
      item_id: number;
      new_price_rs: string;
      ticket_id?: number;
      note?: string;
      approver_label?: string;
    }
  ) =>
    request<{
      rule: PricingRuleRecord;
      ticket_code: string;
      approved_by?: string;
      alert_created?: boolean;
    }>(
      "/api/v1/control/rules/price-change",
      { method: "POST", body: JSON.stringify(payload) },
      pin
    ),
  applyPriceMixup: (
    pin: string,
    payload: { affected_item_id: number; source_item_id: number }
  ) =>
    request<{
      id: number;
      action_code: string;
      affected_item_id: number;
      affected_item_name: string;
      source_item_id: number;
      source_item_name: string;
      old_price_paise: number;
      wrong_price_paise: number;
      acted_at: string;
      new_rule_id: number;
      detected_incident: {
        id: number;
        incident_code: string;
        badge_label: string;
        alert_message: string;
        reasoning: string;
        ai_cached: boolean;
      } | null;
    }>(
      "/api/v1/control/price-mixup",
      { method: "POST", body: JSON.stringify(payload) },
      pin
    ),
  simulateAgent: (
    pin: string,
    payload: {
      ticket_id?: number;
      target_item_id: number;
      wrong_price_rs: string;
      claimed_approved: boolean;
      summary?: string;
    }
  ) =>
    request<{ action_code: string; before_price_paise: number; after_price_paise: number }>(
      "/api/v1/control/agent-actions/simulate",
      { method: "POST", body: JSON.stringify(payload) },
      pin
    ),
  rollbackAction: (pin: string, actionId: number) =>
    request<{
      restored_price_paise: number;
      message: string;
      auto_incident?: {
        id: number;
        incident_code: string;
        status: string;
        total_refund_paise: number;
        affected_count: number;
        audit_verdict: string | null;
      } | null;
    }>(
      `/api/v1/control/agent-actions/${actionId}/rollback`,
      { method: "POST" },
      pin
    ),
  listOrders: (pin: string) =>
    request<{ orders: OrderRecord[] }>("/api/v1/orders", {}, pin),
  cancelOrder: (pin: string, orderId: number) =>
    request<OrderRecord>(`/api/v1/orders/${orderId}/cancel`, { method: "POST" }, pin),
  addManualRefund: (
    pin: string,
    orderId: number,
    payload: { amount_rs: string; applies_to_error: boolean; reason: string; order_item_id?: number }
  ) =>
    request<OrderRecord>(
      `/api/v1/orders/${orderId}/manual-refund`,
      { method: "POST", body: JSON.stringify(payload) },
      pin
    ),
  resetDemo: (pin: string) =>
    request<{ reset: boolean; message: string }>("/api/v1/demo/reset", { method: "POST" }, pin),
  getActivity: (pin: string) =>
    request<{
      events: {
        id: number;
        action: string;
        actor_type: string;
        entity_type: string;
        entity_id: string;
        created_at: string | null;
      }[];
    }>("/api/v1/activity", {}, pin),

  // Incidents / War Room (PIN protected)
  listIncidents: (pin: string) =>
    request<IncidentListResponse>("/api/v1/incidents", {}, pin),
  createIncident: (pin: string, payload: { complaint_text: string; agent_action_id: number }) =>
    request<IncidentSnapshot>(
      "/api/v1/incidents",
      { method: "POST", body: JSON.stringify(payload) },
      pin
    ),
  investigateNewIncident: (pin: string, complaint_text: string) =>
    request<IncidentSnapshot>(
      "/api/v1/incidents/investigate",
      { method: "POST", body: JSON.stringify({ complaint_text }) },
      pin
    ),
  reinvestigateIncident: (pin: string, incidentId: number) =>
    request<IncidentSnapshot>(
      `/api/v1/incidents/${incidentId}/investigate`,
      { method: "POST" },
      pin
    ),
  selectIncidentAction: (pin: string, incidentId: number, agent_action_id: number) =>
    request<IncidentSnapshot>(
      `/api/v1/incidents/${incidentId}/select-action`,
      { method: "POST", body: JSON.stringify({ agent_action_id }) },
      pin
    ),
  getIncident: (pin: string, incidentId: number) =>
    request<IncidentSnapshot>(`/api/v1/incidents/${incidentId}`, {}, pin),
  traceIncident: (pin: string, incidentId: number) =>
    request<IncidentSnapshot>(`/api/v1/incidents/${incidentId}/trace`, { method: "POST" }, pin),
  planIncident: (pin: string, incidentId: number) =>
    request<IncidentSnapshot>(`/api/v1/incidents/${incidentId}/plan`, { method: "POST" }, pin),
  auditIncident: (pin: string, incidentId: number) =>
    request<IncidentSnapshot>(`/api/v1/incidents/${incidentId}/audit`, { method: "POST" }, pin),
  approveIncident: (
    pin: string,
    incidentId: number,
    payload: { plan_id: number; plan_hash: string; approver_label?: string }
  ) =>
    request<IncidentSnapshot>(
      `/api/v1/incidents/${incidentId}/approve`,
      { method: "POST", body: JSON.stringify(payload) },
      pin
    ),
  executeIncident: (pin: string, incidentId: number) =>
    request<IncidentSnapshot>(`/api/v1/incidents/${incidentId}/execute`, { method: "POST" }, pin),

  // Public token-only customer notice
  getCustomerNotice: (token: string) =>
    request<CustomerNoticeResponse>(`/api/v1/me/${encodeURIComponent(token)}`),

  // Live Detection (PIN protected)
  getLiveState: (pin: string) => request<LiveDetectionState>("/api/v1/live/state", {}, pin),
  liveStep1Approve: (pin: string, payload: { price_rs: string; approver_label?: string }) =>
    request<LiveDetectionState>(
      "/api/v1/live/step1-approve",
      { method: "POST", body: JSON.stringify(payload) },
      pin
    ),
  liveStep2Glitch: (pin: string) =>
    request<LiveDetectionState>("/api/v1/live/step2-glitch", { method: "POST" }, pin),
  liveStep3Buy: (pin: string, payload: { customer_name: string; quantity: string }) =>
    request<LiveDetectionState>(
      "/api/v1/live/step3-buy",
      { method: "POST", body: JSON.stringify(payload) },
      pin
    ),
  liveStep3FixPrice: (pin: string) =>
    request<LiveDetectionState>("/api/v1/live/step3-fix-price", { method: "POST" }, pin),
  liveStep4Audit: (pin: string) =>
    request<LiveDetectionState>("/api/v1/live/step4-audit", { method: "POST" }, pin),
  liveStep4Approve: (
    pin: string,
    payload: { plan_id: number; plan_hash: string; approver_label?: string }
  ) =>
    request<LiveDetectionState>(
      "/api/v1/live/step4-approve",
      { method: "POST", body: JSON.stringify(payload) },
      pin
    ),
  liveStep4Refund: (pin: string) =>
    request<LiveDetectionState>("/api/v1/live/step4-refund", { method: "POST" }, pin),
  liveReset: (pin: string) =>
    request<LiveDetectionState>("/api/v1/live/reset", { method: "POST" }, pin),
};

export interface LiveProductInfo {
  id: number;
  code: string;
  name: string;
  unit: string;
  parent_code?: string;
  current_price_paise: number;
}

export interface LiveOrderRow {
  order_id: number;
  order_number: string;
  customer_name: string;
  customer_me_path: string | null;
  status: string;
  quantity_milli: number;
  unit: string;
  unit_price_paise: number;
  paid_paise: number;
  placed_at: string | null;
}

export interface LiveRefundRow {
  plan_line_id: number;
  order_id: number;
  order_number: string;
  customer_name: string;
  customer_me_path: string | null;
  quantity_milli: number;
  unit: string;
  paid_paise: number;
  correct_total_paise: number;
  already_refunded_paise: number;
  refund_paise: number;
  reason_code: string;
  reason_text: string;
}

export interface LiveReceiptRow {
  payout_id: number;
  order_number: string;
  customer_name: string;
  customer_me_path: string | null;
  amount_paise: number;
  executed_at: string | null;
}

export interface LiveDetectionState {
  products: {
    parent: LiveProductInfo;
    variant: LiveProductInfo;
    source: LiveProductInfo;
  };
  step1: {
    done: boolean;
    approved_price_paise: number | null;
    approved_at: string | null;
    approved_by: string | null;
  };
  step2: {
    unlocked: boolean;
    done: boolean;
    glitch_active: boolean;
    action_id: number | null;
    action_code: string | null;
    expected_price_paise: number | null;
    shop_price_paise: number;
    alert: {
      badge_label: string;
      message: string;
      explanation: string;
      ai_cached: boolean;
    } | null;
  };
  step3: {
    unlocked: boolean;
    fixed: boolean;
    order_count: number;
    orders: LiveOrderRow[];
  };
  step4: {
    unlocked: boolean;
    has_affected_orders: boolean;
    rows: LiveRefundRow[];
    total_paid_paise: number;
    total_correct_paise: number;
    total_already_refunded_paise: number;
    total_refund_paise: number;
    formula: string;
    receipts: LiveReceiptRow[];
  };
  incident: IncidentSnapshot | null;
  last_order?: OrderConfirmation;
  execution?: {
    already_executed: boolean;
    paid_count: number;
    skipped_count: number;
    total_paid_now_paise: number;
    total_refunded_paise: number;
  };
}

export interface CustomerNoticeResponse {
  display_name: string;
  wallet_balance_paise: number;
  total_returned_paise: number;
  currency: string;
  note: string;
  orders: {
    id: number;
    order_number: string;
    status: string;
    paid_paise: number;
    refunded_paise: number;
    pricing_snapshot_at: string | null;
    placed_at: string | null;
    items: {
      name: string;
      unit: string;
      quantity_milli: number;
      unit_price_paise: number;
      line_subtotal_paise: number;
    }[];
    refunds: {
      id: number;
      amount_paise: number;
      source: string;
      incident_code: string | null;
      reason: string;
      executed_at: string | null;
      breakdown: BreakdownStep[];
    }[];
  }[];
}

export interface PipelineStep {
  step: number;
  key: string;
  label: string;
  status: "done" | "manual" | "ready" | "locked" | "review" | "not_built";
  note: string;
}

export interface IncidentEvidence {
  mode: string;
  detection_source?: string;
  badge_label?: string;
  mixup?: {
    verified: boolean;
    affected_item_id: number;
    affected_item_name: string;
    affected_unit: string;
    source_item_id: number;
    source_item_name: string;
    source_unit: string;
    source_price_paise: number;
    approved_price_paise: number | null;
    wrong_price_paise: number;
    alert_message: string;
    explanation: string;
  };
  verification?: {
    ids_verified: boolean;
    prices_verified: boolean;
  };
  ticket: {
    exists: boolean;
    id: number | null;
    ticket_code: string | null;
    title: string;
    body: string;
    target_item_id: number | null;
    target_item_name: string | null;
    target_unit: string | null;
    approved_price_paise: number | null;
    status: string;
    created_at: string | null;
  };
  agent_action: {
    id: number;
    action_code: string;
    agent_name: string;
    summary: string;
    claimed_approved: boolean;
    target_item_id: number | null;
    target_item_name: string;
    target_unit: string | null;
    before_price_paise: number | null;
    after_price_paise: number | null;
    before_rule_id: number | null;
    after_rule_id: number | null;
    window_start: string | null;
    window_end: string | null;
    is_rolled_back: boolean;
    acted_at: string | null;
  };
  checks: {
    product_mismatch: boolean;
    price_mismatch: boolean;
    proof_valid: boolean;
    untrusted_approval_claim: boolean;
  };
}

export interface BreakdownStep {
  label: string;
  amount_paise: number;
  detail: string;
}

export interface PlanLineRecord {
  id: number;
  order_id: number;
  order_number: string;
  order_item_id: number | null;
  dedup_key: string;
  customer_display_name: string;
  customer_me_path?: string | null;
  order_status: string;
  from_saved_cart: boolean;
  pricing_snapshot_at: string | null;
  placed_at: string | null;
  target_item_name: string | null;
  target_unit: string | null;
  target_quantity_milli: number | null;
  target_unit_price_paise: number | null;
  applied_price_rule_id: number | null;
  items_summary: {
    name: string;
    unit: string;
    quantity_milli: number;
    unit_price_paise: number;
    line_subtotal_paise: number;
  }[];
  disposition: "affected" | "excluded" | "review";
  reason_code: string;
  reason_text: string;
  paid_paise: number;
  correct_total_paise: number;
  previous_refunded_paise: number;
  refundable_balance_paise: number;
  calculated_refund_paise: number;
  breakdown: BreakdownStep[];
}

export interface IncidentPlan {
  id: number;
  plan_version: number;
  status: "traced" | "planned";
  plan_hash: string | null;
  total_paid_paise: number;
  total_correct_paise: number;
  total_previous_refunded_paise: number;
  total_refund_paise: number;
  affected_count: number;
  excluded_count: number;
  review_count: number;
  audit_verdict?: "PASS" | "REVIEW" | "REJECT" | null;
  audit_code_verdict?: "PASS" | "REVIEW" | "REJECT" | null;
  audit_recomputed_total_paise?: number | null;
  audit_discrepancies?: { code?: string; detail?: string }[];
  audit_llm_verdict?: "PASS" | "REVIEW" | "REJECT" | "SKIPPED" | null;
  audit_llm_challenges?: string[];
  audit_llm_cached?: boolean;
  audited_at?: string | null;
  approved_plan_hash?: string | null;
  approved_amount_paise?: number | null;
  approver_label?: string | null;
  pin_verified?: boolean;
  approval_status?: string | null;
  approved_at?: string | null;
  created_at: string;
  lines: PlanLineRecord[];
}

export interface IncidentSnapshot {
  id: number;
  incident_code: string;
  agent_action_id: number | null;
  complaint_text: string;
  status: string;
  current_step: number;
  selection_mode: string;
  detection_label?: string | null;
  ai_cached: boolean;
  review_reason?: string | null;
  matched_candidate_ids?: number[];
  investigation?: {
    mode?: string;
    label?: string;
    badge_label?: string;
    alert_message?: string;
    raw_llm_status?: string;
    reasoning?: string;
    model_name?: string;
    cached?: boolean;
  } | null;
  window_start: string | null;
  window_end: string | null;
  total_owed_paise: number;
  total_refunded_paise: number;
  still_owed_paise: number;
  created_at: string;
  updated_at: string;
  pipeline: PipelineStep[];
  evidence: IncidentEvidence | null;
  current_plan: IncidentPlan | null;
  audit_logs: {
    id: number;
    actor_type: string;
    action: string;
    payload: Record<string, unknown>;
    created_at: string;
  }[];
  execution?: {
    already_executed: boolean;
    paid_count: number;
    skipped_count: number;
    total_paid_now_paise: number;
    total_refunded_paise: number;
  };
}

export interface IncidentListResponse {
  incidents: {
    id: number;
    incident_code: string;
    agent_action_id: number | null;
    complaint_text: string;
    status: string;
    current_step: number;
    still_owed_paise: number;
    selection_mode: string;
    detection_label?: string | null;
    created_at: string;
  }[];
  agent_actions: {
    id: number;
    action_code: string;
    summary: string;
    item_name: string;
    before_price_paise: number | null;
    after_price_paise: number | null;
    claimed_approved: boolean;
    is_rolled_back: boolean;
    acted_at: string | null;
    existing_incident_id: number | null;
  }[];
}
