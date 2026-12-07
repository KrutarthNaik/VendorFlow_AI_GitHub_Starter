const apiHost = window.location.hostname === 'localhost' ? '127.0.0.1' : window.location.hostname
const API_BASE = (import.meta.env.VITE_API_URL || `${window.location.protocol}//${apiHost}:8000/api/v1`).replace(/\/+$/, '')
let authToken: string | null = null

export type UserRole = 'ADMIN'|'REQUESTER'|'APPROVER'
export type CurrentUser = {id:number;email:string;full_name:string;role:UserRole;is_active:boolean;created_at:string|null}
export type ManagedUser = CurrentUser
export type ProcurementSettings = {minimum_supplier_count:number}

export function setAuthToken(token:string|null) {
  authToken = token
  if (token) localStorage.setItem('vendorflow_access_token',token)
  else localStorage.removeItem('vendorflow_access_token')
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  if (authToken) headers.set('Authorization',`Bearer ${authToken}`)
  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, {...options,headers})
  } catch (error) {
    if (error instanceof TypeError) throw new Error('Cannot connect to the server. Please verify the backend is running.')
    throw error
  }
  if (response.status===401 && authToken && path!=='/auth/login') {
    setAuthToken(null)
    window.dispatchEvent(new Event('vendorflow:session-expired'))
  }
  if (!response.ok) {
    if (response.status >= 500) throw new Error('Server error. Please try again.')
    if (path === '/auth/login' && response.status === 401) throw new Error('Incorrect email or password.')
    let message = `Request failed (${response.status})`
    try { const body = await response.json(); message = body.detail || message } catch { /* keep fallback */ }
    throw new Error(message)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export type Quote = {
  id: number; vendor_id?:number|null; supplier_id?: number|null; vendor_name: string; original_filename: string; currency: string; total_amount: number;
  document_hash?: string|null; extraction_method?:string; field_evidence?:Record<string,{source_text?:string;page_number?:number|null;extraction_method?:string;verified_by?:string;verified_at?:string}>;
  subtotal: number; subtotal_reported: boolean; tax_amount: number; tax_amount_reported: boolean; gst_type: 'IGST'|'CGST_SGST'|'UNSPECIFIED';
  supplier_gstin: string|null; shipping_amount: number; shipping_amount_reported: boolean; total_amount_reported: boolean; components_match_total: boolean|null;
  delivery_days: number; warranty_months: number; specification_match: number; needs_review: boolean; field_sources: Record<string,string>;
  source_document_checked: boolean; source_checked_by: string|null; source_checked_at: string|null; extracted_text:string;
}
export type QuoteReviewPayload = {
  source_document_checked: true; currency: 'INR'|'USD'|'EUR'; subtotal: number; tax_amount: number; shipping_amount: number; total_amount: number;
  delivery_days: number; warranty_months: number; specification_match: number; gst_type: Quote['gst_type']; supplier_gstin: string;
}
export type QuotationRiskFinding = {risk_type:string;severity:'low'|'medium'|'high';quote_id:number|null;vendor_name:string;evidence:Record<string,unknown>;explanation:string;corrective_action:string;blocking:boolean}
export type Recommendation = {
  id: number; recommended_quote_id: number | null; score_total: number; score_breakdown: Record<string, number>;
  explanation: string; risks: string[]; risk_findings?:QuotationRiskFinding[]; policy_passed: boolean; is_stale:boolean;
}
export type PurchaseRequest = {
  id: number; request_number: string; title: string; description: string; category: string; quantity: number;
  unit: string; budget_amount: number; currency: string; required_by: string | null; status: string;
  delivery_state: string|null; delivery_pincode: string|null;
  quotes_count: number; approvals_count:number; recommendation: Recommendation | null; purchase_order: {id:number; supplier_id:number|null; po_number: string; vendor_name: string; total_amount: number; currency: string; status: string} | null;
}
export type AnalysisQuote = {quote_id:number;vendor_name:string;total_amount:number;currency:string;delivery_days:number;warranty_months:number;score:number;score_breakdown:Record<string,number>;eligible:boolean}
export type Analysis = { request_id: number; status: string; policy_passed: boolean; policy_checks: {name: string; passed: boolean; detail: string}[]; risk_findings?:QuotationRiskFinding[]; recommendation: Recommendation; quotes: AnalysisQuote[] }
export type Audit = {id:number; actor:string; event_type:string; message:string; details:Record<string, unknown>; created_at:string}
export type SupplierProfile = {id:number; name:string; vendor_name:string; contact_name:string; email:string; phone:string; address:string; tax_identifier:string; category:string; is_active:boolean; notes:string; created_at:string|null; updated_at:string|null}
export type SupplierPerformance = {id:number; purchase_order_id:number; supplier_id:number|null; vendor_name:string; on_time:boolean; specification_matched:boolean; quality_rating:number|null; notes:string; created_at:string}
export type SupplierSummary = SupplierProfile & {order_count:number; on_time_rate:number; specification_match_rate:number; average_quality_rating:number|null; quote_count:number}
export type SupplierPerformanceSummary = SupplierSummary & {reviews:SupplierPerformance[]}
export type SupplierHistory = {quotes:{id:number;vendor_name:string;request_id:number;request_number:string;filename:string;total_amount:number;currency:string;created_at:string|null}[];requests:{id:number;request_number:string;title:string;status:string}[];purchase_orders:{id:number;po_number:string;request_id:number;total_amount:number;currency:string;status:string;created_at:string|null}[];audit_events:{id:number;actor:string;event_type:string;details:Record<string,unknown>;created_at:string|null}[]}
export type Analytics = {
  period:{start_date:string|null;end_date:string|null};
  requests:{total:number;by_status:{status:string;count:number}[]};
  spend_by_currency:{currency:string;request_count:number;budget_total:number;recommended_total:number;recommended_count:number;without_recommendation_count:number}[];
  average_potential_savings_percent:number|null;
  requests_with_savings_comparison:number;
  supplier_performance:{
    review_count:number;on_time_count:number;on_time_rate:number|null;
    suppliers:{supplier_name:string;review_count:number;on_time_count:number;specification_match_count:number;on_time_rate:number;specification_match_rate:number;average_quality_rating:number|null}[];
  };
}

export const api = {
  health: () => request<{status:string}>('/health'),
  authStatus: () => request<{initialized:boolean}>('/auth/status'),
  login: (email:string,password:string) =>
    request<{user:CurrentUser;access_token:string;token_type:string}>('/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email,password})}),
  currentUser: () => request<CurrentUser>('/auth/me'),
  logout: () => request<{status:string}>('/auth/logout',{method:'POST'}),
  changePassword: (current_password:string,new_password:string) =>
    request<{status:string;access_token:string;token_type:string}>('/auth/password',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({current_password,new_password})}),
  listUsers: () => request<ManagedUser[]>('/users'),
  createUser: (data:{email:string;full_name:string;password:string;role:Exclude<UserRole,'ADMIN'>}) =>
    request<ManagedUser>('/users',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}),
  setUserActive: (id:number,is_active:boolean) =>
    request<ManagedUser>(`/users/${id}/active`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({is_active})}),
  procurementSettings: () => request<ProcurementSettings>('/procurement-settings'),
  updateProcurementSettings: (data:ProcurementSettings) =>
    request<ProcurementSettings>('/procurement-settings',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}),
  listRequests: (filters:{search?:string;status?:string;category?:string}={}) => {
    const params=new URLSearchParams()
    Object.entries(filters).forEach(([key,value])=>{if(value)params.set(key,value)})
    return request<PurchaseRequest[]>(`/purchase-requests${params.size?`?${params.toString()}`:''}`)
  },
  analytics: (startDate:string,endDate:string) => {
    const params = new URLSearchParams()
    if (startDate) params.set('start_date',startDate)
    if (endDate) params.set('end_date',endDate)
    return request<Analytics>(`/analytics${params.size?`?${params.toString()}`:''}`)
  },
  getRequest: (id:number) => request<PurchaseRequest & {quotes:Quote[]}> (`/purchase-requests/${id}`),
  createRequest: (data: Record<string, unknown>) => request<PurchaseRequest>('/purchase-requests', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)}),
  updateRequest: (id:number,data:Record<string,unknown>) => request<PurchaseRequest>(`/purchase-requests/${id}`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}),
  cancelRequest: (id:number) => request<{status:string}>(`/purchase-requests/${id}/cancel`,{method:'POST'}),
  archiveRequest: (id:number) => request<{status:string}>(`/purchase-requests/${id}/archive`,{method:'POST'}),
  deleteRequest: (id:number) => request<void>(`/purchase-requests/${id}`,{method:'DELETE'}),
  uploadQuote: (id:number, vendor:string, file:File, supplierId?:number, taxDetails?:{supplier_gstin:string;gst_type:string;tax_amount_override:string;shipping_amount_override:string}) => {
    const form = new FormData(); form.append('vendor_name', vendor); form.append('file', file)
    if (supplierId !== undefined) form.append('supplier_id', String(supplierId))
    if (taxDetails) {
      form.append('supplier_gstin', taxDetails.supplier_gstin)
      form.append('gst_type', taxDetails.gst_type)
      if (taxDetails.tax_amount_override) form.append('tax_amount_override', taxDetails.tax_amount_override)
      if (taxDetails.shipping_amount_override) form.append('shipping_amount_override', taxDetails.shipping_amount_override)
    }
    return request<Quote & {missing_fields:string[]; extracted_preview:string}>(`/purchase-requests/${id}/quotes`, {method:'POST', body:form})
  },
  reviewQuote: (requestId:number, quoteId:number, data:QuoteReviewPayload) =>
    request<Quote>(`/purchase-requests/${requestId}/quotes/${quoteId}/review`, {method:'PATCH', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)}),
  deleteQuote: (requestId:number,quoteId:number) => request<void>(`/purchase-requests/${requestId}/quotes/${quoteId}`,{method:'DELETE'}),
  quoteDocumentUrl: (requestId:number, quoteId:number) => `${API_BASE}/purchase-requests/${requestId}/quotes/${quoteId}/document`,
  analyze: (id:number) => request<Analysis>(`/purchase-requests/${id}/analyze`, {method:'POST'}),
  approve: (id:number, decision:string, comment:string) => request<{status:string;request_status:string}>(`/purchase-requests/${id}/approval`, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({decision,comment})}),
  createPO: (id:number) => request<{id:number;supplier_id:number|null;po_number:string;vendor_name:string;total_amount:number;currency:string;status:string}>(`/purchase-requests/${id}/purchase-order`, {method:'POST'}),
  audit: (id:number) => request<Audit[]>(`/purchase-requests/${id}/audit`),
  listSuppliers: (filters:{search?:string;category?:string}={}) => {const params=new URLSearchParams();Object.entries(filters).forEach(([key,value])=>{if(value)params.set(key,value)});return request<SupplierSummary[]>(`/suppliers${params.size?`?${params}`:''}`)},
  getSupplier: (id:number) => request<SupplierProfile>(`/suppliers/${id}`),
  supplierHistory: (id:number) => request<SupplierProfile & SupplierHistory>(`/suppliers/${id}/history`),
  deactivateSupplier: (id:number) => request<SupplierProfile>(`/suppliers/${id}/deactivate`,{method:'POST'}),
  createSupplier: (data:Omit<SupplierProfile, 'id'|'vendor_name'|'is_active'|'created_at'|'updated_at'>) =>
    request<SupplierProfile>('/suppliers', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)}),
  updateSupplier: (id:number, data:Omit<SupplierProfile, 'id'|'vendor_name'|'is_active'|'created_at'|'updated_at'>) =>
    request<SupplierProfile>(`/suppliers/${id}`, {method:'PATCH', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)}),
  supplierPerformance: (supplierId:number|string) => typeof supplierId === 'number'
    ? request<SupplierPerformanceSummary>(`/suppliers/${supplierId}/performance`)
    : request<SupplierPerformanceSummary>(`/suppliers/performance?vendor_name=${encodeURIComponent(supplierId)}`),
  recordSupplierPerformance: (purchaseOrderId:number, data:{order_fulfilled:boolean;on_time:boolean;specification_matched:boolean;quality_rating:number|null;notes:string}) =>
    request<SupplierPerformance>(`/purchase-orders/${purchaseOrderId}/performance`, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)}),
}
