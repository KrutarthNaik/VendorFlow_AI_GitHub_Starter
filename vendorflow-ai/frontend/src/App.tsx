import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { Activity, Archive, BadgeCheck, BarChart3, Ban, Bot, Building2, Check, ChevronRight, CircleAlert, ClipboardList, FileCheck2, FileUp, GitBranch, KeyRound, LoaderCircle, LogOut, Plus, RefreshCw, ShieldCheck, Sparkles, Trash2, UploadCloud, Users, X } from 'lucide-react'
import { api, setAuthToken, type Analysis, type Analytics, type Audit, type CurrentUser, type ManagedUser, type ProcurementSettings, type PurchaseRequest, type Quote, type QuoteReviewPayload, type SupplierHistory, type SupplierPerformanceSummary, type SupplierProfile, type SupplierSummary, type UserRole } from './lib/api'
import './performance.css'

const money = (value:number, currency='INR') => new Intl.NumberFormat('en-IN', {style:'currency',currency,maximumFractionDigits:0}).format(value)
const quotedMoney = (value:number, currency='INR') => new Intl.NumberFormat('en-IN', {style:'currency',currency,minimumFractionDigits:2,maximumFractionDigits:2}).format(value)
const statusLabel = (status:string) => status.replaceAll('_',' ').toLowerCase().replace(/^\w/, c=>c.toUpperCase())
const isRequestClosed = (status:string) => ['APPROVED','REJECTED','PO_DRAFTED','CANCELLED','ARCHIVED'].includes(status)
const isSupportedCurrency = (currency:string):currency is 'INR'|'USD'|'EUR' => ['INR','USD','EUR'].includes(currency)
const indianStates = ['Andhra Pradesh','Arunachal Pradesh','Assam','Bihar','Chhattisgarh','Goa','Gujarat','Haryana','Himachal Pradesh','Jharkhand','Karnataka','Kerala','Madhya Pradesh','Maharashtra','Manipur','Meghalaya','Mizoram','Nagaland','Odisha','Punjab','Rajasthan','Sikkim','Tamil Nadu','Telangana','Tripura','Uttar Pradesh','Uttarakhand','West Bengal','Andaman and Nicobar Islands','Chandigarh','Dadra and Nagar Haveli and Daman and Diu','Delhi','Jammu and Kashmir','Ladakh','Lakshadweep','Puducherry']
const gstTypeLabel = (type:string) => type==='IGST' ? 'IGST' : type==='CGST_SGST' ? 'CGST + SGST' : 'Not specified'
const fieldSourceLabel = (source?:string, reported?:boolean) => {
  const value = source ?? (reported ? 'EXTRACTED' : 'MISSING')
  return value==='EXTRACTED' ? 'Extracted' : value==='ENTERED' ? 'Entered' : value==='ESTIMATED' ? 'Estimated' : value==='CALCULATED' ? 'Calculated' : value==='MANUAL'||value==='MANUALLY_VERIFIED' ? 'Manually verified' : 'Missing'
}
const extractionMethodLabel = (method?:string) => method==='OCR' ? 'Local OCR' : method==='PDF_TEXT' ? 'Native PDF text' : method==='PDF_TEXT_OCR' ? 'PDF text + OCR' : method==='TEXT' ? 'Text extraction' : method==='OPENAI_STRUCTURED' ? 'Assisted extraction' : method || 'Extraction method unavailable'

export default function App() {
  const [activeView,setActiveView] = useState<'procurement'|'suppliers'|'analytics'|'users'|'settings'>('procurement')
  const [currentUser,setCurrentUser] = useState<CurrentUser|null>(null)
  const [authReady,setAuthReady] = useState(false)
  const [authEmail,setAuthEmail] = useState('')
  const [authPassword,setAuthPassword] = useState('')
  const [authError,setAuthError] = useState('')
  const [authenticating,setAuthenticating] = useState(false)
  const authenticationInFlightRef = useRef(false)
  const [showPasswordChange,setShowPasswordChange] = useState(false)
  const [currentPassword,setCurrentPassword] = useState('')
  const [newPassword,setNewPassword] = useState('')
  const [savingPassword,setSavingPassword] = useState(false)
  const [items,setItems] = useState<PurchaseRequest[]>([])
  const [selectedId,setSelectedId] = useState<number|null>(null)
  const selectedRequestIdRef = useRef<number|null>(null)
  const selectionVersionRef = useRef(0)
  const refreshSequenceRef = useRef(0)
  const [detail,setDetail] = useState<(PurchaseRequest & {quotes:Quote[]})|null>(null)
  const [requestSearch,setRequestSearch] = useState('')
  const [requestStatusFilter,setRequestStatusFilter] = useState('')
  const [requestCategoryFilter,setRequestCategoryFilter] = useState('')
  const [analysis,setAnalysis] = useState<Analysis|null>(null)
  const [audit,setAudit] = useState<Audit[]>([])
  const [performance,setPerformance] = useState<SupplierPerformanceSummary|null>(null)
  const [suppliers,setSuppliers] = useState<SupplierSummary[]>([])
  const [selectedSupplier,setSelectedSupplier] = useState<SupplierPerformanceSummary|null>(null)
  const [supplierHistory,setSupplierHistory] = useState<SupplierHistory|null>(null)
  const [supplierSearch,setSupplierSearch] = useState('')
  const [supplierCategory,setSupplierCategory] = useState('')
  const [directoryLoading,setDirectoryLoading] = useState(false)
  const [error,setError] = useState('')
  const [notice,setNotice] = useState('')
  const [showCreate,setShowCreate] = useState(false)
  const [editingRequestId,setEditingRequestId] = useState<number|null>(null)
  const [showUpload,setShowUpload] = useState(false)
  const [showSupplierForm,setShowSupplierForm] = useState(false)
  const [editingSupplierId,setEditingSupplierId] = useState<number|null>(null)
  const [creating,setCreating] = useState(false)
  const [uploading,setUploading] = useState(false)
  const [analyzing,setAnalyzing] = useState(false)
  const [approving,setApproving] = useState(false)
  const [poLoading,setPoLoading] = useState(false)
  const [savingPerformance,setSavingPerformance] = useState(false)
  const [orderFulfilled,setOrderFulfilled] = useState(false)
  const [onTime,setOnTime] = useState<'yes'|'no'|''>('')
  const [specificationMatched,setSpecificationMatched] = useState<'yes'|'no'|''>('')
  const [qualityRating,setQualityRating] = useState('')
  const [performanceNotes,setPerformanceNotes] = useState('')
  const [requestForm,setRequestForm] = useState({title:'20 Business Laptops',description:'20 laptops with 16GB RAM, 512GB SSD and 3-year onsite warranty.',category:'IT Equipment',quantity:'20',unit:'laptops',budget_amount:'1350000',currency:'INR',required_by:'',delivery_state:'',delivery_pincode:''})
  const [vendorName,setVendorName] = useState('')
  const [supplierChoice,setSupplierChoice] = useState('')
  const [quoteTaxForm,setQuoteTaxForm] = useState({supplier_gstin:'',gst_type:'UNSPECIFIED',tax_amount_override:'',shipping_amount_override:''})
  const [file,setFile] = useState<File|null>(null)
  const [uploadError,setUploadError] = useState('')
  const [comment,setComment] = useState('')
  const [backendOnline,setBackendOnline] = useState(false)
  const [supplierForm,setSupplierForm] = useState({name:'',contact_name:'',email:'',phone:'',address:'',tax_identifier:'',category:'General',notes:''})

  useEffect(() => {
    const expireSession = () => setCurrentUser(null)
    window.addEventListener('vendorflow:session-expired',expireSession)
    async function initializeSession() {
      const savedToken = localStorage.getItem('vendorflow_access_token')
      setAuthToken(savedToken)
      try {
        if (savedToken) {
          try { setCurrentUser(await api.currentUser()) }
          catch { setAuthToken(null) }
        }
      } catch (e) {
        setAuthError(e instanceof Error ? e.message : 'Could not connect to backend')
      } finally { setAuthReady(true) }
    }
    void initializeSession()
    return () => window.removeEventListener('vendorflow:session-expired',expireSession)
  }, [])

  const refresh = useCallback(async (id?:number|null) => {
    const requestedId = id ?? selectedRequestIdRef.current
    if (requestedId !== null && selectedRequestIdRef.current !== null && requestedId !== selectedRequestIdRef.current) return
    const sequence = ++refreshSequenceRef.current
    try {
      const [list, health, supplierList] = await Promise.all([api.listRequests(),api.health(),api.listSuppliers()])
      if (sequence !== refreshSequenceRef.current) return
      setItems(list); setBackendOnline(health.status === 'ok'); setSuppliers(supplierList)
      const target = requestedId ?? list[0]?.id ?? null
      if (target) {
        if (selectedRequestIdRef.current === null) selectedRequestIdRef.current = target
        const d = await api.getRequest(target)
        const events = await api.audit(target)
        const supplierPerformance = d.purchase_order ? await api.supplierPerformance(d.purchase_order.supplier_id ?? d.purchase_order.vendor_name) : null
        if (selectedRequestIdRef.current !== target || sequence !== refreshSequenceRef.current) return
        setDetail(d); setSelectedId(target); setAudit(events); setPerformance(supplierPerformance)
        if (d.recommendation) {
          // Analyze endpoint provides policy checks and quote ranking; preserve it only for the active session.
          setAnalysis(prev => prev?.request_id === target ? prev : null)
        } else setAnalysis(null)
      } else if (selectedRequestIdRef.current === null && sequence === refreshSequenceRef.current) {
        setDetail(null); setSelectedId(null); setAudit([]); setAnalysis(null); setPerformance(null)
      }
      if (sequence === refreshSequenceRef.current && (requestedId === null || selectedRequestIdRef.current === requestedId || requestedId === undefined)) setError('')
    } catch (e) {
      if (sequence === refreshSequenceRef.current && (requestedId === null || selectedRequestIdRef.current === requestedId || requestedId === undefined)) {
        setBackendOnline(false)
        setError(e instanceof Error ? e.message : 'Could not connect to backend')
      }
    }
  }, [])

  useEffect(() => {
    if (authReady && currentUser) void refresh()
  }, [authReady,currentUser,refresh])

  function selectRequest(id:number) {
    selectionVersionRef.current += 1
    selectedRequestIdRef.current = id
    setSelectedId(id)
    setDetail(null)
    setAnalysis(null)
    setAudit([])
    setPerformance(null)
    setShowUpload(false)
    void refresh(id)
  }

  async function submitAuthentication(event:FormEvent) {
    event.preventDefault()
    if(authenticationInFlightRef.current)return
    authenticationInFlightRef.current=true
    setAuthenticating(true); setAuthError('')
    try {
      const result = await api.login(authEmail,authPassword)
      setAuthToken(result.access_token)
      setCurrentUser(result.user)
      setAuthPassword('')
    } catch (e) {
      setAuthError(e instanceof Error ? e.message : 'Authentication failed')
    } finally { authenticationInFlightRef.current=false; setAuthenticating(false) }
  }

  async function signOut() {
    let logoutError = ''
    try { await api.logout() }
    catch(e) { logoutError = e instanceof Error ? e.message : 'Could not revoke the current session' }
    selectionVersionRef.current += 1
    setAuthToken(null)
    setCurrentUser(null)
    setActiveView('procurement')
    setDetail(null)
    setItems([])
    setAnalysis(null)
    selectedRequestIdRef.current = null
    if (logoutError) setAuthError(`Signed out locally, but server logout failed: ${logoutError}`)
  }

  async function submitPasswordChange(event:FormEvent) {
    event.preventDefault()
    setSavingPassword(true); setError(''); setNotice('')
    try {
      const response = await api.changePassword(currentPassword,newPassword)
      setAuthToken(response.access_token)
      setCurrentPassword(''); setNewPassword(''); setShowPasswordChange(false)
      setNotice('Password changed successfully.')
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not change password') }
    finally { setSavingPassword(false) }
  }

  async function openSupplierDirectory() {
    setActiveView('suppliers')
    setDirectoryLoading(true)
    setError('')
    try { setSuppliers(await api.listSuppliers()) }
    catch(e) { setError(e instanceof Error ? e.message : 'Could not load suppliers') }
    finally { setDirectoryLoading(false) }
  }

  async function viewSupplier(supplierId:number) {
    setSelectedSupplier(null)
    setError('')
    try { const [summary,history]=await Promise.all([api.supplierPerformance(supplierId),api.supplierHistory(supplierId)]);setSelectedSupplier(summary);setSupplierHistory(history) }
    catch(e) { setError(e instanceof Error ? e.message : 'Could not load supplier history') }
  }

  function startSupplierCreate() {
    setEditingSupplierId(null)
    setSupplierForm({name:'',contact_name:'',email:'',phone:'',address:'',tax_identifier:'',category:'General',notes:''})
    setShowSupplierForm(true)
  }

  function startSupplierEdit(supplier:SupplierProfile) {
    setEditingSupplierId(supplier.id)
    setSupplierForm({name:supplier.name,contact_name:supplier.contact_name,email:supplier.email,phone:supplier.phone,address:supplier.address,tax_identifier:supplier.tax_identifier,category:supplier.category,notes:supplier.notes})
    setShowSupplierForm(true)
  }

  async function saveSupplier(e:FormEvent) {
    e.preventDefault()
    setCreating(true); setError(''); setNotice('')
    try {
      const supplier = editingSupplierId === null
        ? await api.createSupplier(supplierForm)
        : await api.updateSupplier(editingSupplierId,supplierForm)
      const [list, summary] = await Promise.all([api.listSuppliers(),api.supplierPerformance(supplier.id)])
      setSuppliers(list); setSelectedSupplier(summary); setShowSupplierForm(false)
      setSupplierHistory(await api.supplierHistory(supplier.id))
      setNotice(editingSupplierId === null ? `Created supplier profile for ${supplier.name}.` : `Updated supplier profile for ${supplier.name}.`)
    } catch(e) { setError(e instanceof Error ? e.message : 'Could not save supplier profile') } finally { setCreating(false) }
  }

  const stats = useMemo(() => ({total:items.length, waiting:items.filter(x=>['PENDING_APPROVAL','NEEDS_REVIEW'].includes(x.status)).length, completed:items.filter(x=>['PO_DRAFTED'].includes(x.status)).length}),[items])
  const filteredItems = useMemo(()=>items.filter(item=>(!requestSearch||[item.title,item.request_number,item.description].some(value=>value.toLowerCase().includes(requestSearch.toLowerCase())))&&(!requestStatusFilter||item.status===requestStatusFilter)&&(!requestCategoryFilter||item.category===requestCategoryFilter)),[items,requestSearch,requestStatusFilter,requestCategoryFilter])
  const filteredSuppliers = useMemo(()=>suppliers.filter(supplier=>(!supplierSearch||[supplier.name,supplier.email,supplier.category].some(value=>value.toLowerCase().includes(supplierSearch.toLowerCase())))&&(!supplierCategory||supplier.category===supplierCategory)),[suppliers,supplierSearch,supplierCategory])

  async function createRequest(e:FormEvent) {
    e.preventDefault(); setCreating(true); setError(''); setNotice('')
    try {
      const values={...requestForm,quantity:Number(requestForm.quantity),budget_amount:Number(requestForm.budget_amount),required_by:requestForm.required_by || null}
      if(editingRequestId!==null) {
        const updated=await api.updateRequest(editingRequestId,values)
        setAnalysis(null)
        setShowCreate(false);setEditingRequestId(null);setNotice(`Updated ${updated.request_number}`);await refresh(updated.id)
      } else {
        const created=await api.createRequest(values)
        setShowCreate(false);setNotice(`Created ${created.request_number}`);selectRequest(created.id)
      }
    } catch(e) { setError(e instanceof Error ? e.message : 'Could not save request') } finally { setCreating(false) }
  }

  function editRequest() {
    if(!detail||isRequestClosed(detail.status))return
    setEditingRequestId(detail.id)
    setRequestForm({title:detail.title,description:detail.description,category:detail.category,quantity:String(detail.quantity),unit:detail.unit,budget_amount:String(detail.budget_amount),currency:detail.currency,required_by:detail.required_by ?? '',delivery_state:detail.delivery_state ?? '',delivery_pincode:detail.delivery_pincode ?? ''})
    setShowCreate(true)
  }

  async function cancelRequest() {
    if(!detail)return
    setError('');setNotice('')
    try { await api.cancelRequest(detail.id);setAnalysis(null);setNotice('Purchase request cancelled.');await refresh(detail.id) }
    catch(e){setError(e instanceof Error?e.message:'Could not cancel request')}
  }

  async function archiveRequest() {
    if(!detail)return
    setError('');setNotice('')
    try { await api.archiveRequest(detail.id);setNotice('Purchase request archived with its decision history.');await refresh(detail.id) }
    catch(e){setError(e instanceof Error?e.message:'Could not archive request')}
  }

  async function deleteRequest() {
    if(!detail)return
    setError('');setNotice('')
    try { await api.deleteRequest(detail.id);selectedRequestIdRef.current=null;setSelectedId(null);setDetail(null);setNotice('Unused purchase request deleted.');await refresh(null) }
    catch(e){setError(e instanceof Error?e.message:'Could not delete request')}
  }

  async function deleteQuote(quote:Quote) {
    if(!detail||isRequestClosed(detail.status))return
    setError('');setNotice('')
    try { await api.deleteQuote(detail.id,quote.id);setAnalysis(null);setNotice(`Quotation from ${quote.vendor_name} deleted. Upload a replacement if needed.`);await refresh(detail.id) }
    catch(e){setError(e instanceof Error?e.message:'Could not delete quotation')}
  }

  async function uploadQuote(e:FormEvent) {
    e.preventDefault(); if (!selectedId || !file || !supplierChoice || (supplierChoice==='new'&&!vendorName.trim())) return
    if (detail && isRequestClosed(detail.status)) return
    setUploading(true); setError(''); setNotice('')
    try {
      const supplierId = supplierChoice==='new' ? undefined : Number(supplierChoice)
      const result = await api.uploadQuote(selectedId,supplierChoice==='new'?vendorName:'',file,supplierId,quoteTaxForm)
      setNotice(`Quotation uploaded for ${result.vendor_name}${result.needs_review ? ' — please review extracted fields' : ''}.`)
      setFile(null); setVendorName(''); setSupplierChoice(''); setQuoteTaxForm({supplier_gstin:'',gst_type:'UNSPECIFIED',tax_amount_override:'',shipping_amount_override:''}); setShowUpload(false); setAnalysis(null); await refresh(selectedId)
    } catch(e) { setError(e instanceof Error ? e.message : 'Upload failed') } finally { setUploading(false) }
  }

  async function runAnalysis() {
    if (!selectedId) return
    const requestId = selectedId
    const selectionVersion = selectionVersionRef.current
    setAnalyzing(true); setError(''); setNotice('')
    try {
      const result = await api.analyze(requestId)
      if (selectedRequestIdRef.current === requestId && selectionVersionRef.current === selectionVersion) {
        setAnalysis(result)
        setNotice(result.policy_passed ? 'Analysis complete. Human approval is required.' : 'Analysis complete. Resolve policy checks before approval.')
        await refresh(requestId)
      }
    } catch(e) {
      if (selectedRequestIdRef.current === requestId && selectionVersionRef.current === selectionVersion) setError(e instanceof Error ? e.message : 'Analysis failed')
    } finally { setAnalyzing(false) }
  }

  async function saveQuoteReview(quoteId:number, payload:QuoteReviewPayload) {
    if (!selectedId) return
    setError(''); setNotice('')
    await api.reviewQuote(selectedId,quoteId,payload)
    setAnalysis(null)
    await refresh(selectedId)
    setNotice('Quote review saved. Run analysis again to update the comparison.')
  }

  async function decide(decision:string) {
    if (!selectedId) return
    setApproving(true); setError(''); setNotice('')
    try { const result = await api.approve(selectedId,decision,comment); setNotice(`Decision recorded: ${statusLabel(result.status)}`); setComment(''); await refresh(selectedId) }
    catch(e) { setError(e instanceof Error ? e.message : 'Could not save decision') } finally { setApproving(false) }
  }

  async function generatePO() {
    if (!selectedId) return
    setPoLoading(true); setError(''); setNotice('')
    try { const po = await api.createPO(selectedId); setNotice(`Draft ${po.po_number} created. It has not been sent to the supplier.`); await refresh(selectedId) }
    catch(e) { setError(e instanceof Error ? e.message : 'Could not create PO') } finally { setPoLoading(false) }
  }

  async function submitPerformance(e:FormEvent) {
    e.preventDefault()
    if (!detail?.purchase_order || !orderFulfilled || !onTime || !specificationMatched) return
    setSavingPerformance(true); setError(''); setNotice('')
    try {
      await api.recordSupplierPerformance(detail.purchase_order.id, {
        order_fulfilled: orderFulfilled,
        on_time: onTime === 'yes',
        specification_matched: specificationMatched === 'yes',
        quality_rating: qualityRating ? Number(qualityRating) : null,
        notes: performanceNotes,
      })
      setNotice(`Supplier performance recorded for ${detail.purchase_order.vendor_name}.`)
      setOrderFulfilled(false); setOnTime(''); setSpecificationMatched(''); setQualityRating(''); setPerformanceNotes('')
      await refresh(selectedId)
    } catch(e) { setError(e instanceof Error ? e.message : 'Could not record supplier performance') } finally { setSavingPerformance(false) }
  }

  if (!authReady) return <div className="auth-loading"><LoaderCircle className="spin" size={24}/><span>Checking your session…</span></div>
  if (!currentUser) return <AuthScreen email={authEmail} setEmail={setAuthEmail} password={authPassword} setPassword={setAuthPassword} error={authError} submitting={authenticating} onSubmit={submitAuthentication}/>
  const user = currentUser
  const canRequest = user.role==='REQUESTER' || user.role==='ADMIN'
  const canReview = user.role==='REQUESTER' || user.role==='ADMIN'
  const canApprove = user.role==='APPROVER' || user.role==='ADMIN'

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-mark"><Building2 size={20}/></div><div><strong>vendorflow<span>ai</span></strong><small>PROCUREMENT INTELLIGENCE</small></div></div>
      <div className="workspace-label">WORKSPACE</div>
      <button className={`nav-item ${activeView==='procurement'?'active':''}`} onClick={()=>setActiveView('procurement')}><ClipboardList size={17}/> Procurement</button>
      <button className={`nav-item ${activeView==='suppliers'?'active':''}`} onClick={()=>void openSupplierDirectory()}><Building2 size={17}/> Vendors</button>
      {user.role==='ADMIN'&&<button className={`nav-item ${activeView==='users'?'active':''}`} onClick={()=>setActiveView('users')}><Users size={17}/> User accounts</button>}
      {user.role==='ADMIN'&&<button className={`nav-item ${activeView==='settings'?'active':''}`} onClick={()=>setActiveView('settings')}><ShieldCheck size={17}/> Procurement settings</button>}
      <button className={`nav-item ${activeView==='analytics'?'active':''}`} onClick={()=>setActiveView('analytics')}><BarChart3 size={17}/> Analytics</button>
      <div className="sidebar-bottom"><div className="user-avatar">{user.full_name.slice(0,2).toUpperCase()}</div><div><strong>{user.full_name}</strong><small>{user.role.replaceAll('_',' ')}</small></div><button className="icon-button" onClick={()=>setShowPasswordChange(true)} title="Change password"><KeyRound size={15}/></button><button className="icon-button" onClick={signOut} title="Sign out"><LogOut size={15}/></button><span className={`connection-dot ${backendOnline?'online':''}`} title={backendOnline?'Backend connected':'Backend offline'}/></div>
    </aside>

    <main className="main-area">
      <header className="topbar"><div><div className="eyebrow">OPERATIONS / {activeView==='procurement'?'PROCUREMENT':activeView==='suppliers'?'SUPPLIERS':activeView==='analytics'?'ANALYTICS':activeView==='settings'?'PROCUREMENT SETTINGS':'USER ACCOUNTS'}</div><h1>{activeView==='procurement'?'Procurement workspace':activeView==='suppliers'?'Supplier directory':activeView==='analytics'?'Procurement analytics':activeView==='settings'?'Procurement settings':'User accounts'}</h1><p>{activeView==='procurement'?'Turn supplier documents into clear, auditable decisions.':activeView==='suppliers'?'Review supplier history from completed orders.':activeView==='analytics'?'Track requests, recommended spend, quote savings and supplier outcomes.':activeView==='settings'?'Configure procurement policy thresholds.':'Manage workspace access and roles.'}</p></div><div className="top-actions"><span className={`system-status ${backendOnline?'':'offline'}`}><i/> {backendOnline?'System operational':'Backend offline'}</span>{activeView==='procurement'&&<button className="icon-button" onClick={()=>void refresh()} title="Refresh"><RefreshCw size={17}/></button>}{activeView==='suppliers'&&<button className="icon-button" onClick={()=>void openSupplierDirectory()} title="Refresh"><RefreshCw size={17}/></button>}{activeView==='procurement'&&canRequest&&<button className="primary-button" onClick={()=>{setEditingRequestId(null);setShowCreate(true)}}><Plus size={17}/> New request</button>}</div></header>
      {error && <div className="alert error"><CircleAlert size={17}/><span>{error}</span><button onClick={()=>setError('')}><X size={16}/></button></div>}
      {notice && <div className="alert success"><Check size={17}/><span>{notice}</span><button onClick={()=>setNotice('')}><X size={16}/></button></div>}

      {activeView==='procurement' ? <>
      <section className="stat-grid">
        <StatCard icon={<ClipboardList size={18}/>} label="Purchase requests" value={stats.total.toString()} foot="All requests in workspace" />
        <StatCard icon={<Activity size={18}/>} label="Awaiting attention" value={stats.waiting.toString()} foot="Approval or review needed" />
        <StatCard icon={<FileCheck2 size={18}/>} label="Draft POs created" value={stats.completed.toString()} foot="Human-approved drafts" />
        <StatCard icon={<ShieldCheck size={18}/>} label="Human approval" value="Required" foot="No automatic purchasing" />
      </section>

      <div className="content-grid">
        <section className="panel requests-panel">
          <div className="panel-heading"><div><h2>Purchase requests</h2><p>Manage requests and supplier quotes</p></div><button className="text-button" onClick={()=>void refresh()}>Refresh <RefreshCw size={14}/></button></div>
          <div className="request-filters"><input aria-label="Search requests" placeholder="Search title, number or description" value={requestSearch} onChange={e=>setRequestSearch(e.target.value)}/><select aria-label="Filter by status" value={requestStatusFilter} onChange={e=>setRequestStatusFilter(e.target.value)}><option value="">All statuses</option>{[...new Set(items.map(item=>item.status))].sort().map(status=><option key={status} value={status}>{statusLabel(status)}</option>)}</select><select aria-label="Filter by category" value={requestCategoryFilter} onChange={e=>setRequestCategoryFilter(e.target.value)}><option value="">All categories</option>{[...new Set(items.map(item=>item.category))].sort().map(category=><option key={category}>{category}</option>)}</select></div>
          {items.length===0 ? <div className="empty-state"><div className="empty-icon"><ClipboardList size={25}/></div><h3>No purchase requests yet</h3><p>Create your first request to compare supplier quotations.</p>{canRequest&&<button className="primary-button" onClick={()=>{setEditingRequestId(null);setShowCreate(true)}}><Plus size={16}/> Create request</button>}</div> : filteredItems.length===0 ? <div className="inline-empty">No requests match these search filters.</div> : <div className="request-list">{filteredItems.map(item=><button key={item.id} className={`request-row ${selectedId===item.id?'selected':''}`} onClick={()=>selectRequest(item.id)}><div className="request-icon"><FileCheck2 size={18}/></div><div className="request-info"><strong>{item.title}</strong><small>{item.request_number} · {item.quotes_count} quote(s)</small></div><span className={`status-pill ${item.status.toLowerCase()}`}>{statusLabel(item.status)}</span><ChevronRight size={16} className="row-chevron"/></button>)}</div>}
        </section>

        <section className="panel detail-panel">
          {!detail ? <div className="empty-state compact"><div className="empty-icon"><Sparkles size={24}/></div><h3>Select a request</h3><p>Your procurement workflow will appear here.</p></div> : <>
            <div className="detail-heading"><div><div className="eyebrow">{detail.request_number}</div><h2>{detail.title}</h2><p>{detail.description || 'No additional description provided.'}</p></div><div className="detail-request-actions"><span className={`status-pill ${detail.status.toLowerCase()}`}>{statusLabel(detail.status)}</span>{canRequest&&!isRequestClosed(detail.status)&&<><button className="secondary-button" onClick={editRequest}>Edit</button><button className="danger-button" onClick={()=>void cancelRequest()}><Ban size={14}/> Cancel</button>{detail.quotes_count===0&&detail.approvals_count===0&&<button className="danger-button" onClick={()=>{if(window.confirm('Delete this unused purchase request?'))void deleteRequest()}}><Trash2 size={14}/> Delete</button>}</>}{canRequest&&detail.approvals_count>0&&['REJECTED','CANCELLED','PO_DRAFTED'].includes(detail.status)&&<button className="secondary-button" onClick={()=>void archiveRequest()}><Archive size={14}/> Archive</button>}</div></div>
            <div className="request-meta"><Meta label="Quantity" value={`${detail.quantity} ${detail.unit}`} /><Meta label="Budget" value={money(detail.budget_amount,detail.currency)} /><Meta label="Category" value={detail.category}/><Meta label="Deliver to" value={[detail.delivery_state,detail.delivery_pincode].filter(Boolean).join(' · ') || 'Not specified'}/></div>
            <div className="section-divider"/>
            <div className="section-title"><div><h3>Supplier quotations</h3><p>Upload PDF, TXT, CSV, JPG or PNG quotations</p></div>{canRequest&&<button className="secondary-button" disabled={isRequestClosed(detail.status)} onClick={()=>{setUploadError('');setShowUpload(true)}}><UploadCloud size={16}/> Upload quote</button>}</div>
            <p className="tax-disclaimer">Cost details are supplier-reported or extracted from the quote. GSTIN registration and tax treatment are not verified; confirm them with your finance or tax adviser.</p>
            {detail.quotes.length===0 ? <div className="inline-empty">No quotations uploaded. Add at least two suppliers to run a comparison.</div> : <div className="quote-list">{detail.quotes.map(q=><div className="quote-card" key={q.id}>
              <div className="vendor-mark"><Building2 size={16}/></div><div className="quote-main"><strong>{q.vendor_name}</strong><small>{q.original_filename}{q.needs_review?' · Needs review':!q.source_document_checked?' · Source check required':''}{q.supplier_gstin?` · GSTIN ${q.supplier_gstin}`:''}</small><span className="extraction-status">{extractionMethodLabel(q.extraction_method)} · {q.source_document_checked?'Source checked':q.needs_review?'Review required':'Awaiting source check'}</span></div><div className="quote-price"><strong>{money(q.total_amount,q.currency)}</strong><small>{fieldSourceLabel(q.field_sources?.total_amount,q.total_amount_reported)} total · {q.delivery_days || '—'} day delivery</small></div>{canReview&&!isRequestClosed(detail.status)&&<button className="danger-button quote-delete" title="Delete or replace quotation" onClick={()=>{if(window.confirm(`Delete ${q.original_filename}? You can upload a replacement.`))void deleteQuote(q)}}><Trash2 size={14}/> Replace</button>}
              <div className="quote-cost-breakdown">
                <div><small>Base price · {fieldSourceLabel(q.field_sources?.subtotal,q.subtotal_reported)}</small><strong>{q.subtotal_reported?quotedMoney(q.subtotal,q.currency):'Not stated'}</strong></div>
                <div><small>GST ({gstTypeLabel(q.gst_type)}) · {fieldSourceLabel(q.field_sources?.tax_amount,q.tax_amount_reported)}</small><strong>{q.tax_amount_reported?quotedMoney(q.tax_amount,q.currency):'Not stated'}</strong></div>
                <div><small>Delivery · {fieldSourceLabel(q.field_sources?.shipping_amount,q.shipping_amount_reported)}</small><strong>{q.shipping_amount_reported?quotedMoney(q.shipping_amount,q.currency):'Not stated'}</strong></div>
                <div className="cost-total"><small>Total payable · {fieldSourceLabel(q.field_sources?.total_amount,q.total_amount_reported)}</small><strong>{quotedMoney(q.total_amount,q.currency)}</strong></div>
                {(!q.supplier_gstin||!q.tax_amount_reported||q.gst_type==='UNSPECIFIED'||!q.shipping_amount_reported) && <span className="cost-warning"><CircleAlert size={13}/> Check missing GSTIN, tax type, tax, or delivery details against the supplier quote.</span>}
                {!q.total_amount_reported && <span className="cost-warning"><CircleAlert size={13}/> Total payable is estimated from components; confirm it against the supplier's stated total.</span>}
                {q.components_match_total===false && <span className="cost-warning"><CircleAlert size={13}/> Components do not add up to the stated total. Verify the quote; no adjustment was made.</span>}
              </div>
              <QuoteReviewPanel requestId={detail.id} quote={q} disabled={!canReview||isRequestClosed(detail.status)} onSave={payload=>saveQuoteReview(q.id,payload)}/>
            </div>)}</div>}
            <div className="workflow-actions">{canRequest&&<button className="primary-button" disabled={detail.quotes.length<2||analyzing||isRequestClosed(detail.status)} onClick={()=>void runAnalysis()}>{analyzing?<LoaderCircle className="spin" size={16}/>:<Sparkles size={16}/>} {analyzing?'Analyzing…':detail.quotes.length<2?'Upload quotes to analyze':'Run procurement analysis'}</button>}<span className="action-hint">{canRequest?(detail.quotes.length<2?`Upload at least ${2-detail.quotes.length} more quotation${2-detail.quotes.length===1?'':'s'} to enable analysis (${detail.quotes.length}/2 uploaded).`:detail.quotes.some(q=>!q.source_document_checked||q.needs_review)?'Analysis can run, but only quotes confirmed against their source documents will appear in the comparison.':'Ready: complete, source-checked quotes can be compared.'):'Your role is read-only for analysis actions.'}</span></div>
            {(analysis || (detail.recommendation&&!detail.recommendation.is_stale)) && <div className="analysis-block"><div className="section-divider"/><div className="section-title"><div><h3><Bot size={17}/> Agent analysis</h3><p>Explainable scoring and policy checks</p></div>{analysis?.policy_passed && <span className="success-label"><BadgeCheck size={15}/> Policy checks passed</span>}</div>
              {analysis && <div className="policy-grid">{analysis.policy_checks.map(c=><div className={`policy-check ${c.passed?'passed':'failed'}`} key={c.name}><span>{c.passed?<Check size={14}/>:<CircleAlert size={14}/>}</span><div><strong>{c.name.replaceAll('_',' ')}</strong><small>{c.detail}</small></div></div>)}</div>}
              {(analysis?.risk_findings ?? detail.recommendation?.risk_findings ?? []).length>0 && <section className="quotation-risk-list" aria-label="Quotation discrepancy warnings"><div className="risk-list-heading"><strong>Quotation discrepancy warnings</strong><small>Advisory findings; policy checks determine eligibility separately.</small></div>{(analysis?.risk_findings ?? detail.recommendation?.risk_findings ?? []).map((risk,index)=><article className={`quotation-risk-card severity-${risk.severity}`} key={`${risk.risk_type}-${risk.quote_id}-${index}`}><div className="quotation-risk-top"><strong>{risk.risk_type.replaceAll('_',' ')}</strong><span>{risk.severity} warning</span></div><small className="quotation-risk-vendor">{risk.vendor_name}{risk.quote_id?` · Quote #${risk.quote_id}`:''}</small><p>{risk.explanation}</p><div className="quotation-risk-evidence">{Object.entries(risk.evidence||{}).map(([key,value])=><span key={key}><b>{key.replaceAll('_',' ')}:</b> {Array.isArray(value)?value.join(', '):typeof value==='object'?JSON.stringify(value):String(value)}</span>)}</div><small><b>Next step:</b> {risk.corrective_action}</small></article>)}</section>}
              {analysis?.quotes?.length ? <div className="ranking-list">{analysis.quotes.map((q,index)=><div className={`ranking-row ${index===0?'winner':''}`} key={q.quote_id}><div className="rank-number">{index+1}</div><div className="rank-vendor"><strong>{q.vendor_name}</strong><small>Price {q.score_breakdown.price} · Specs {q.score_breakdown.specification} · Delivery {q.score_breakdown.delivery} · Warranty {q.score_breakdown.warranty}</small></div><div className="rank-score"><strong>{q.score.toFixed(1)}</strong><small>/ 100</small></div></div>)}</div> : null}
              {(analysis?.recommendation || detail.recommendation) && <div className="recommendation-card"><div className="recommendation-header"><Sparkles size={16}/><strong>Recommendation</strong></div><p>{(analysis?.recommendation || detail.recommendation)?.explanation}</p>{((analysis?.recommendation || detail.recommendation)?.risks || []).map((risk,i)=><div className="risk-item" key={i}><CircleAlert size={14}/>{risk}</div>)}</div>}
              {detail.status==='PENDING_APPROVAL' && canApprove && <div className="approval-box"><div><strong>Human approval required</strong><small>Review the comparison before approving this recommendation.</small></div><textarea value={comment} onChange={e=>setComment(e.target.value)} placeholder="Approval notes (optional)" rows={2}/><div className="approval-actions"><button className="secondary-button" disabled={approving} onClick={()=>void decide('CHANGES_REQUESTED')}>Request changes</button><button className="danger-button" disabled={approving} onClick={()=>void decide('REJECTED')}>Reject</button><button className="primary-button" disabled={approving} onClick={()=>void decide('APPROVED')}>{approving?<LoaderCircle className="spin" size={15}/>:<Check size={15}/>} Approve</button></div></div>}
              {detail.status==='PENDING_APPROVAL' && !canApprove && <div className="inline-empty">Waiting for an Approver to review this recommendation.</div>}
              {detail.status==='APPROVED' && canApprove && <div className="approved-box"><BadgeCheck size={18}/><div><strong>Recommendation approved</strong><small>You can now create a draft purchase order.</small></div><button className="primary-button" disabled={poLoading} onClick={()=>void generatePO()}>{poLoading?<LoaderCircle className="spin" size={15}/>:<FileCheck2 size={15}/>} Create draft PO</button></div>}
              {detail.purchase_order && <div className="po-box"><div className="po-icon"><FileCheck2 size={18}/></div><div><strong>{detail.purchase_order.po_number}</strong><small>Draft for {detail.purchase_order.vendor_name} · {money(detail.purchase_order.total_amount,detail.purchase_order.currency)}</small></div><span className="status-pill">DRAFT</span></div>}
              {detail.purchase_order && <section className="performance-section">
                <div className="section-title"><div><h3><Activity size={16}/> Supplier performance</h3><p>Historical outcomes are informational and do not affect quote scores.</p></div></div>
                {performance && <div className="performance-metrics">
                  <div><strong>{performance.order_count}</strong><small>Reviewed orders</small></div>
                  <div><strong>{performance.order_count ? `${performance.on_time_rate}%` : '—'}</strong><small>On-time delivery</small></div>
                  <div><strong>{performance.order_count ? `${performance.specification_match_rate}%` : '—'}</strong><small>Matched specification</small></div>
                  <div><strong>{performance.average_quality_rating ?? '—'}{performance.average_quality_rating ? ' / 5' : ''}</strong><small>Average quality</small></div>
                </div>}
                {performance?.reviews.length ? <div className="performance-history">{performance.reviews.map(review=><div className="performance-review" key={review.id}>
                  <div><strong>{review.on_time ? 'On time' : 'Late'} · {review.specification_matched ? 'Matched specification' : 'Specification issue'}</strong><small>{new Date(review.created_at).toLocaleDateString()}{review.quality_rating ? ` · Quality ${review.quality_rating}/5` : ''}</small>{review.notes && <p>{review.notes}</p>}</div>
                </div>)}</div> : <div className="inline-empty performance-empty">No completed-order history for this supplier yet.</div>}
                {performance?.reviews.some(review=>review.purchase_order_id===detail.purchase_order?.id) ? <p className="performance-recorded">Performance has already been recorded for this purchase order.</p> : canRequest &&
                  <form className="performance-form" onSubmit={submitPerformance}>
                    <strong>Record an outcome after fulfillment</strong>
                    <p>Draft POs are not sent by this app. Record an outcome only after the supplier has fulfilled the order outside the prototype.</p>
                    <label className="performance-check"><input type="checkbox" checked={orderFulfilled} onChange={e=>setOrderFulfilled(e.target.checked)} required/> I confirm this order has been fulfilled.</label>
                    <fieldset className="performance-options"><legend>Was the order delivered on time?</legend>
                      <label className="performance-check"><input type="radio" name="on-time" value="yes" checked={onTime==='yes'} onChange={()=>setOnTime('yes')} required/> Yes</label>
                      <label className="performance-check"><input type="radio" name="on-time" value="no" checked={onTime==='no'} onChange={()=>setOnTime('no')} required/> No</label>
                    </fieldset>
                    <fieldset className="performance-options"><legend>Did the order match the specification?</legend>
                      <label className="performance-check"><input type="radio" name="specification-matched" value="yes" checked={specificationMatched==='yes'} onChange={()=>setSpecificationMatched('yes')} required/> Yes</label>
                      <label className="performance-check"><input type="radio" name="specification-matched" value="no" checked={specificationMatched==='no'} onChange={()=>setSpecificationMatched('no')} required/> No</label>
                    </fieldset>
                    <label className="performance-field">Quality rating (optional)<select value={qualityRating} onChange={e=>setQualityRating(e.target.value)}><option value="">Not rated</option><option value="1">1 — Poor</option><option value="2">2 — Fair</option><option value="3">3 — Good</option><option value="4">4 — Very good</option><option value="5">5 — Excellent</option></select></label>
                    <label className="performance-field">Notes (optional)<textarea value={performanceNotes} onChange={e=>setPerformanceNotes(e.target.value)} maxLength={1000} rows={2} placeholder="Add relevant delivery or quality details"/></label>
                    <button className="secondary-button" disabled={savingPerformance||!orderFulfilled}>{savingPerformance?<LoaderCircle className="spin" size={15}/>:<Check size={15}/>} Record supplier outcome</button>
                  </form>}
              </section>}
            </div>}
            <div className="section-divider"/><div className="section-title"><div><h3><GitBranch size={17}/> Audit trail</h3><p>Key workflow actions</p></div></div>
            {audit.length===0?<div className="inline-empty">No activity yet.</div>:<div className="audit-list">{audit.map(event=><div className="audit-row" key={event.id}><span className="audit-dot"/><div><strong>{event.message}</strong><small>{event.event_type.replaceAll('_',' ')} · {event.actor} · {new Date(event.created_at).toLocaleString()}</small></div></div>)}</div>}
          </>}
        </section>
      </div>
      </> : activeView==='analytics' ? <AnalyticsPanel/> : activeView==='suppliers' ? <section className="supplier-directory panel">
        <div className="directory-heading"><div><h2>Vendor directory</h2><p>Registered vendors with linked quotation, request and purchase order history.</p></div><div className="directory-actions"><button className="secondary-button" disabled={directoryLoading} onClick={()=>void openSupplierDirectory()}>{directoryLoading?<LoaderCircle className="spin" size={15}/>:<RefreshCw size={15}/>} Refresh</button>{canRequest&&<button className="primary-button" onClick={startSupplierCreate}><Plus size={15}/> New vendor</button>}</div></div>
        <div className="form-row"><label>Search vendors<input value={supplierSearch} onChange={event=>setSupplierSearch(event.target.value)} placeholder="Name, email or category"/></label><label>Category<select value={supplierCategory} onChange={event=>setSupplierCategory(event.target.value)}><option value="">All categories</option>{Array.from(new Set(suppliers.map(supplier=>supplier.category))).sort().map(category=><option key={category}>{category}</option>)}</select></label></div>
        {directoryLoading ? <div className="inline-empty">Loading supplier directory…</div> : suppliers.length===0 ? <div className="directory-empty"><Building2 size={24}/><strong>No supplier profiles yet</strong><p>Create a profile now, or add one while uploading a quotation.</p>{canRequest&&<button className="primary-button" onClick={startSupplierCreate}><Plus size={15}/> Create supplier profile</button>}</div> : <div className="directory-layout">
          <div className="supplier-directory-list">{filteredSuppliers.map(supplier=><button className={`supplier-directory-card ${selectedSupplier?.id===supplier.id?'selected':''}`} key={supplier.id} onClick={()=>void viewSupplier(supplier.id)}>
            <div className="supplier-directory-name"><span className="vendor-mark"><Building2 size={16}/></span><strong>{supplier.name}</strong><span className={`status-pill ${supplier.is_active?'approved':'cancelled'}`}>{supplier.is_active?'Active':'Inactive'}</span></div><small>{supplier.category}</small>
            <div className="supplier-directory-stats"><span><strong>{supplier.order_count}</strong><small>orders</small></span><span><strong>{supplier.on_time_rate}%</strong><small>on time</small></span><span><strong>{supplier.specification_match_rate}%</strong><small>spec match</small></span><span><strong>{supplier.average_quality_rating ?? '—'}{supplier.average_quality_rating!==null?' / 5':''}</strong><small>quality</small></span></div>
          </button>)}</div>
          <section className="supplier-history-panel">
            {!selectedSupplier ? <div className="directory-empty compact"><Building2 size={22}/><strong>Select a supplier</strong><p>Review their recorded order outcomes and notes.</p></div> : <>
              <div className="supplier-history-heading"><div><div className="eyebrow">SUPPLIER PROFILE</div><h2>{selectedSupplier.name}</h2><p>{selectedSupplier.order_count} reviewed order(s) · {selectedSupplier.quote_count} quote(s)</p></div>{canRequest&&<button className="secondary-button" onClick={()=>startSupplierEdit(selectedSupplier)}><Check size={14}/> Edit profile</button>}</div>
              <div className="supplier-contact"><span>{selectedSupplier.contact_name || 'No contact name'}</span><span>{selectedSupplier.email || 'No email'}</span><span>{selectedSupplier.phone || 'No phone'}</span><span>{selectedSupplier.address || 'No address'}</span><span>{selectedSupplier.tax_identifier || 'No GSTIN / tax identifier'}</span><span>Category: {selectedSupplier.category}</span>{selectedSupplier.notes&&<p>{selectedSupplier.notes}</p>}</div>
              {canRequest&&selectedSupplier.is_active&&<button className="danger-button" onClick={async()=>{if(!window.confirm(`Deactivate ${selectedSupplier.name}? Existing history will be preserved.`))return;try{const result=await api.deactivateSupplier(selectedSupplier.id);setSuppliers(await api.listSuppliers());setSelectedSupplier({...selectedSupplier,...result});setSupplierHistory(await api.supplierHistory(result.id));setNotice(`${result.name} deactivated.`)}catch(error){setError(error instanceof Error?error.message:'Could not deactivate vendor')}}}>Deactivate vendor</button>}
              <h3>Quotations</h3><div className="performance-history">{(supplierHistory?.quotes??[]).map(quote=><div className="performance-review" key={quote.id}><div><strong>{quote.filename} · {quotedMoney(quote.total_amount,quote.currency)}</strong><small>{quote.request_number} · {new Date(quote.created_at??'').toLocaleDateString()}</small></div></div>)}</div>
              <h3>Purchase requests</h3><div className="performance-history">{(supplierHistory?.requests??[]).map(request=><div className="performance-review" key={request.id}><div><strong>{request.title}</strong><small>{request.request_number} · {statusLabel(request.status)}</small></div></div>)}</div>
              <h3>Purchase orders</h3><div className="performance-history">{(supplierHistory?.purchase_orders??[]).map(order=><div className="performance-review" key={order.id}><div><strong>{order.po_number} · {quotedMoney(order.total_amount,order.currency)}</strong><small>{statusLabel(order.status)}</small></div></div>)}</div>
              <h3>Vendor activity</h3><div className="performance-history">{(supplierHistory?.audit_events??[]).map(event=><div className="performance-review" key={event.id}><div><strong>{statusLabel(event.event_type)}</strong><small>{event.actor} · {new Date(event.created_at??'').toLocaleString()}</small></div></div>)}</div>
              <div className="performance-history">{selectedSupplier.reviews.map(review=><div className="performance-review" key={review.id}>
                <div><strong>{review.on_time?'On time':'Late'} · {review.specification_matched?'Matched specification':'Specification issue'}</strong><small>{new Date(review.created_at).toLocaleDateString()}{review.quality_rating!==null?` · Quality ${review.quality_rating}/5`:''} · PO #${review.purchase_order_id}</small>{review.notes&&<p>{review.notes}</p>}</div>
              </div>)}</div>
            </>}
          </section>
        </div>}
      </section> : activeView==='users' ? <UserManagementPanel currentUser={user}/> : <ProcurementSettingsPanel/>}
      <footer className="footer"><span>VendorFlow AI · Portfolio MVP</span><span><ShieldCheck size={14}/> Decision support only — purchases require human approval.</span></footer>
    </main>

    {showCreate && <Modal title={editingRequestId===null?'Create purchase request':'Edit purchase request'} onClose={()=>{setShowCreate(false);setEditingRequestId(null)}}><form className="modal-form" onSubmit={createRequest}><label>Request title<input required minLength={3} value={requestForm.title} onChange={e=>setRequestForm({...requestForm,title:e.target.value})}/></label><label>Description<textarea value={requestForm.description} onChange={e=>setRequestForm({...requestForm,description:e.target.value})} rows={3}/></label><div className="form-row"><label>Category<input value={requestForm.category} onChange={e=>setRequestForm({...requestForm,category:e.target.value})}/></label><label>Quantity<input type="number" min="1" value={requestForm.quantity} onChange={e=>setRequestForm({...requestForm,quantity:e.target.value})}/></label></div><div className="form-row"><label>Budget<input type="number" min="1" value={requestForm.budget_amount} onChange={e=>setRequestForm({...requestForm,budget_amount:e.target.value})}/></label><label>Currency<select value={requestForm.currency} onChange={e=>setRequestForm({...requestForm,currency:e.target.value})}><option>INR</option><option>USD</option><option>EUR</option></select></label></div><div className="form-row"><label>Delivery state (optional)<select value={requestForm.delivery_state} onChange={e=>setRequestForm({...requestForm,delivery_state:e.target.value})}><option value="">Select state / UT</option>{indianStates.map(state=><option key={state}>{state}</option>)}</select></label><label>Delivery PIN code (optional)<input inputMode="numeric" pattern="[0-9]{6}" maxLength={6} value={requestForm.delivery_pincode} onChange={e=>setRequestForm({...requestForm,delivery_pincode:e.target.value.replace(/\D/g,'').slice(0,6)})} placeholder="6-digit PIN code"/></label></div><p className="help-text">Enter a destination state or PIN code if known. This is shown as context only; the app does not infer GST treatment.</p><label>Required by (optional)<input type="date" value={requestForm.required_by} onChange={e=>setRequestForm({...requestForm,required_by:e.target.value})}/></label><div className="modal-actions"><button type="button" className="secondary-button" onClick={()=>{setShowCreate(false);setEditingRequestId(null)}}>Cancel</button><button className="primary-button" disabled={creating}>{creating?<LoaderCircle className="spin" size={15}/>:editingRequestId===null?<Plus size={15}/>:<Check size={15}/>} {editingRequestId===null?'Create request':'Save changes'}</button></div></form></Modal>}
    {showUpload && detail && !isRequestClosed(detail.status) && <Modal title="Upload supplier quotation" onClose={()=>setShowUpload(false)}><form className="modal-form" onSubmit={uploadQuote}><label>Supplier profile<select value={supplierChoice} onChange={e=>{setSupplierChoice(e.target.value);setVendorName('')}} required><option value="">Choose supplier…</option><option value="new">Create or match by name</option>{suppliers.filter(supplier=>supplier.is_active).map(supplier=><option key={supplier.id} value={supplier.id}>{supplier.name}</option>)}</select></label>{supplierChoice==='new'&&<label>Supplier name<input required value={vendorName} onChange={e=>setVendorName(e.target.value)} placeholder="e.g. Nova Systems"/></label>}<p className="help-text">{supplierChoice==='new'?'A profile will be created or matched by exact name. For spelling variations, create or select the supplier profile in Vendors.':'Selecting a profile links this quotation to its stable supplier ID.'}</p><div className="form-row"><label>Supplier GSTIN (optional)<input value={quoteTaxForm.supplier_gstin} onChange={e=>setQuoteTaxForm({...quoteTaxForm,supplier_gstin:e.target.value.toUpperCase().replace(/\s/g,'')})} maxLength={15} pattern="[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9]" placeholder="15-character GSTIN"/></label><label>GST type shown on quote<select value={quoteTaxForm.gst_type} onChange={e=>setQuoteTaxForm({...quoteTaxForm,gst_type:e.target.value})}><option value="UNSPECIFIED">Not specified</option><option value="IGST">IGST</option><option value="CGST_SGST">CGST + SGST</option></select></label></div><div className="form-row"><label>GST amount (optional override)<input type="number" min="0" step="0.01" value={quoteTaxForm.tax_amount_override} onChange={e=>setQuoteTaxForm({...quoteTaxForm,tax_amount_override:e.target.value})} placeholder="Use extracted amount if blank"/></label><label>Delivery charges (optional override)<input type="number" min="0" step="0.01" value={quoteTaxForm.shipping_amount_override} onChange={e=>setQuoteTaxForm({...quoteTaxForm,shipping_amount_override:e.target.value})} placeholder="Use extracted amount if blank"/></label></div><p className="help-text">Overrides are supplier-quoted figures entered by you. Leave blank to use document extraction. GSTIN format is checked only; registration is not verified.</p><label className="file-drop"><FileUp size={24}/><strong>{file?.name || 'Choose a quotation file'}</strong><small>PDF, TXT, CSV, JPG or PNG · Up to 10 MB</small><input type="file" accept=".pdf,.txt,.csv,.jpg,.jpeg,.png,application/pdf,text/plain,text/csv,image/jpeg,image/png" onChange={e=>{setFile(e.target.files?.[0] || null);setUploadError('')}} required/></label>{uploadError&&<div className="quote-review-error">{uploadError} You can retry with the same file or choose another.</div>}<div className="modal-actions"><button type="button" className="secondary-button" onClick={()=>setShowUpload(false)}>Cancel</button><button className="primary-button" disabled={uploading||!file||!supplierChoice||(supplierChoice==='new'&&!vendorName.trim())}>{uploading?<LoaderCircle className="spin" size={15}/>:<UploadCloud size={15}/>} {uploading?'Extracting…':uploadError?'Retry upload':'Upload quotation'}</button></div></form></Modal>}
    {showSupplierForm && <Modal title={editingSupplierId===null?'Create vendor':'Edit vendor'} onClose={()=>setShowSupplierForm(false)}><form className="modal-form" onSubmit={saveSupplier}><label>Company name<input required minLength={2} maxLength={160} value={supplierForm.name} onChange={e=>setSupplierForm({...supplierForm,name:e.target.value})}/></label><label>Contact name<input maxLength={120} value={supplierForm.contact_name} onChange={e=>setSupplierForm({...supplierForm,contact_name:e.target.value})}/></label><label>Email<input type="email" maxLength={254} value={supplierForm.email} onChange={e=>setSupplierForm({...supplierForm,email:e.target.value})}/></label><div className="form-row"><label>Phone<input maxLength={40} value={supplierForm.phone} onChange={e=>setSupplierForm({...supplierForm,phone:e.target.value})}/></label><label>Category<input required maxLength={80} value={supplierForm.category} onChange={e=>setSupplierForm({...supplierForm,category:e.target.value})}/></label></div><label>Address<textarea maxLength={1000} rows={2} value={supplierForm.address} onChange={e=>setSupplierForm({...supplierForm,address:e.target.value})}/></label><label>Tax identifier / GSTIN<input maxLength={32} value={supplierForm.tax_identifier} onChange={e=>setSupplierForm({...supplierForm,tax_identifier:e.target.value.toUpperCase()})}/></label><label>Notes<textarea maxLength={2000} rows={3} value={supplierForm.notes} onChange={e=>setSupplierForm({...supplierForm,notes:e.target.value})}/></label><div className="modal-actions"><button type="button" className="secondary-button" onClick={()=>setShowSupplierForm(false)}>Cancel</button><button className="primary-button" disabled={creating}>{creating?<LoaderCircle className="spin" size={15}/>:<Check size={15}/>} {editingSupplierId===null?'Create vendor':'Save changes'}</button></div></form></Modal>}
    {showPasswordChange && <Modal title="Change password" onClose={()=>setShowPasswordChange(false)}><form className="modal-form" onSubmit={submitPasswordChange}><label>Current password<input type="password" autoComplete="current-password" required value={currentPassword} onChange={e=>setCurrentPassword(e.target.value)}/></label><label>New password<input type="password" autoComplete="new-password" minLength={12} required value={newPassword} onChange={e=>setNewPassword(e.target.value)}/></label><p className="help-text">Use at least 12 characters. Password changes apply to your account immediately.</p><div className="modal-actions"><button type="button" className="secondary-button" onClick={()=>setShowPasswordChange(false)}>Cancel</button><button className="primary-button" disabled={savingPassword}>{savingPassword?<LoaderCircle className="spin" size={15}/>:<KeyRound size={15}/>} Change password</button></div></form></Modal>}
  </div>
}

function localDateValue(date:Date) {
  const year=date.getFullYear()
  const month=String(date.getMonth()+1).padStart(2,'0')
  const day=String(date.getDate()).padStart(2,'0')
  return `${year}-${month}-${day}`
}

function AnalyticsPanel() {
  const today=localDateValue(new Date())
  const [range,setRange]=useState('30')
  const [customStart,setCustomStart]=useState('')
  const [customEnd,setCustomEnd]=useState(today)
  const [data,setData]=useState<Analytics|null>(null)
  const [loading,setLoading]=useState(true)
  const [error,setError]=useState('')
  const [refreshKey,setRefreshKey]=useState(0)
  const {startDate,endDate}=useMemo(()=>{
    if(range==='all') return {startDate:'',endDate:''}
    if(range==='custom') return {startDate:customStart,endDate:customEnd}
    const start=new Date()
    start.setDate(start.getDate()-Number(range)+1)
    return {startDate:localDateValue(start),endDate:today}
  },[range,customStart,customEnd,today])

  useEffect(()=>{
    let active=true
    setLoading(true); setError('')
    api.analytics(startDate,endDate)
      .then(result=>{if(active)setData(result)})
      .catch(e=>{if(active)setError(e instanceof Error?e.message:'Could not load analytics')})
      .finally(()=>{if(active)setLoading(false)})
    return ()=>{active=false}
  },[startDate,endDate,refreshKey])

  const statusRows=(data?.requests.by_status??[]).filter(row=>row.count>0)
  const maxStatus=Math.max(1,...statusRows.map(row=>row.count))
  const performance=data?.supplier_performance
  const periodLabel=range==='all'?'All time':range==='custom'?`${startDate||'Beginning'} to ${endDate||'Today'}`:`Last ${range} days`

  return <section className="analytics-page">
    <div className="analytics-toolbar panel">
      <div><strong>Reporting period</strong><small>Requests use request creation dates; supplier results use review dates.</small></div>
      <div className="analytics-filters">
        <select aria-label="Reporting period" value={range} onChange={event=>setRange(event.target.value)}>
          <option value="30">Last 30 days</option><option value="90">Last 90 days</option><option value="365">Last 12 months</option><option value="all">All time</option><option value="custom">Custom dates</option>
        </select>
        {range==='custom'&&<><label>From<input type="date" value={customStart} max={customEnd||today} onChange={event=>setCustomStart(event.target.value)}/></label><label>To<input type="date" value={customEnd} min={customStart||undefined} max={today} onChange={event=>setCustomEnd(event.target.value)}/></label></>}
        <button className="secondary-button" disabled={loading} onClick={()=>setRefreshKey(value=>value+1)}>{loading?<LoaderCircle className="spin" size={15}/>:<RefreshCw size={15}/>} Refresh</button>
      </div>
    </div>
    {error&&<div className="alert error"><CircleAlert size={16}/><span>{error}</span><button onClick={()=>setRefreshKey(value=>value+1)}>Retry</button></div>}
    {loading&&!data?<div className="analytics-loading"><LoaderCircle className="spin" size={20}/> Loading analytics for {periodLabel.toLowerCase()}…</div>:data&&<>
      <div className="analytics-kpis">
        <AnalyticsKpi icon={<ClipboardList size={17}/>} label="Purchase requests" value={data.requests.total.toLocaleString('en-IN')} detail={periodLabel}/>
        <AnalyticsKpi icon={<Activity size={17}/>} label="Awaiting action" value={(data.requests.by_status.find(row=>row.status==='NEEDS_REVIEW')?.count??0)+(data.requests.by_status.find(row=>row.status==='PENDING_APPROVAL')?.count??0)} detail="Needs review or approval"/>
        <AnalyticsKpi icon={<Sparkles size={17}/>} label="Average potential savings" value={data.average_potential_savings_percent===null?'—':`${data.average_potential_savings_percent}%`} detail={`${data.requests_with_savings_comparison} request(s) with 2+ reviewed quotes`}/>
        <AnalyticsKpi icon={<Activity size={17}/>} label="Supplier on-time rate" value={performance?.on_time_rate===null||performance?.on_time_rate===undefined?'—':`${performance.on_time_rate}%`} detail={`${performance?.review_count??0} recorded fulfillment review(s)`}/>
      </div>
      <div className="analytics-grid">
        <section className="analytics-card">
          <div className="analytics-card-heading"><div><h2>Requests by status</h2><p>Current status of requests created in this period</p></div></div>
          {statusRows.length===0?<div className="analytics-empty">No purchase requests in this period.</div>:<div className="status-chart">{statusRows.map(row=><div className="status-chart-row" key={row.status}><span>{statusLabel(row.status)}</span><div className="analytics-track"><i style={{width:`${row.count/maxStatus*100}%`}}/></div><strong>{row.count}</strong></div>)}</div>}
        </section>
        <section className="analytics-card">
          <div className="analytics-card-heading"><div><h2>Recommended spend vs budget</h2><p>Only policy-passed recommendations with a reviewed quote are counted. Not actual spend.</p></div></div>
          {!data.spend_by_currency.length?<div className="analytics-empty">No purchase requests in this period.</div>:<div className="spend-chart">{data.spend_by_currency.map(row=><div className="spend-currency" key={row.currency}>
            <div className="spend-currency-title"><strong>{row.currency}</strong><small>{row.recommended_count} of {row.request_count} request(s) have an eligible recommendation</small></div>
            <div className="spend-row"><span>Budget</span><div className="analytics-track"><i className="budget-bar" style={{width:'100%'}}/></div><strong>{money(row.budget_total,row.currency)}</strong></div>
            <div className="spend-row"><span>Recommended</span><div className="analytics-track"><i className="recommended-bar" style={{width:`${Math.min(100,row.recommended_total/Math.max(1,row.budget_total)*100)}%`}}/></div><strong>{money(row.recommended_total,row.currency)}</strong></div>
          </div>)}</div>}
        </section>
        <section className="analytics-card analytics-suppliers">
          <div className="analytics-card-heading"><div><h2>Supplier performance</h2><p>Manually recorded after an order is fulfilled</p></div></div>
          {!performance?.suppliers.length?<div className="analytics-empty">No supplier performance reviews recorded in this period yet.</div>:<div className="analytics-supplier-list">{performance.suppliers.slice(0,6).map(supplier=><div className="analytics-supplier-row" key={supplier.supplier_name}>
            <span className="vendor-mark"><Building2 size={14}/></span><div className="analytics-supplier-name"><strong>{supplier.supplier_name}</strong><small>{supplier.review_count} review(s) · {supplier.specification_match_rate}% specification match</small></div><div className="analytics-supplier-rate"><strong>{supplier.on_time_rate}%</strong><small>on time</small></div>
          </div>)}</div>}
        </section>
      </div>
      <p className="analytics-disclaimer">Potential savings compares the average to the lowest total among at least two source-checked quotes for the same request and currency. It is not guaranteed savings. Spend totals are grouped by currency and are never converted.</p>
    </>}
  </section>
}

function AnalyticsKpi({icon,label,value,detail}:{icon:ReactNode;label:string;value:string|number;detail:string}) {
  return <article className="analytics-kpi"><span>{icon}</span><small>{label}</small><strong>{value}</strong><p>{detail}</p></article>
}

function AuthScreen({email,setEmail,password,setPassword,error,submitting,onSubmit}:{email:string;setEmail:(value:string)=>void;password:string;setPassword:(value:string)=>void;error:string;submitting:boolean;onSubmit:(event:FormEvent)=>void}) {
  return <main className="auth-page">
    <form className="auth-card" onSubmit={onSubmit}>
      <div className="brand auth-brand"><div className="brand-mark"><Building2 size={20}/></div><div><strong>vendorflow<span>ai</span></strong><small>PROCUREMENT WORKSPACE</small></div></div>
      <h1>Sign in</h1>
      <p>Sign in with the administrator-configured account or one provided by your workspace administrator.</p>
      {error&&<div className="auth-error"><CircleAlert size={15}/>{error}</div>}
      <label>Email<input type="email" autoComplete="username" required value={email} onChange={event=>setEmail(event.target.value)}/></label>
      <label>Password<input type="password" autoComplete="current-password" required value={password} onChange={event=>setPassword(event.target.value)}/></label>
      <button className="primary-button" disabled={submitting}>{submitting?<LoaderCircle className="spin" size={16}/>:<ShieldCheck size={16}/>} Sign in</button>
      <small className="auth-footnote">The first administrator is provisioned through backend environment settings. Access is enforced by the API.</small>
    </form>
  </main>
}

function ProcurementSettingsPanel() {
  const [settings,setSettings] = useState<ProcurementSettings|null>(null)
  const [minimumSupplierCount,setMinimumSupplierCount] = useState('2')
  const [loading,setLoading] = useState(true)
  const [saving,setSaving] = useState(false)
  const [error,setError] = useState('')
  const [notice,setNotice] = useState('')

  const loadSettings = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const current = await api.procurementSettings()
      setSettings(current)
      setMinimumSupplierCount(String(current.minimum_supplier_count))
    } catch(e) { setError(e instanceof Error?e.message:'Could not load procurement settings') }
    finally { setLoading(false) }
  },[])
  useEffect(()=>{void loadSettings()},[loadSettings])

  async function saveSettings(event:FormEvent) {
    event.preventDefault()
    const count = Number(minimumSupplierCount)
    if (!Number.isInteger(count) || count < 2 || count > 100) {
      setError('Enter a whole number between 2 and 100.')
      return
    }
    setSaving(true); setError(''); setNotice('')
    try {
      const updated = await api.updateProcurementSettings({minimum_supplier_count:count})
      setSettings(updated)
      setMinimumSupplierCount(String(updated.minimum_supplier_count))
      setNotice('Procurement policy settings saved.')
    } catch(e) { setError(e instanceof Error?e.message:'Could not save procurement settings') }
    finally { setSaving(false) }
  }

  return <section className="user-admin panel">
    <div className="user-admin-heading"><div><h2>Supplier eligibility policy</h2><p>Set the minimum number of distinct eligible suppliers required for analysis and approval.</p></div><button className="secondary-button" disabled={loading} onClick={()=>void loadSettings()}><RefreshCw size={15}/> Refresh</button></div>
    {error&&<div className="auth-error">{error}</div>}
    {notice&&<div className="user-admin-notice">{notice}</div>}
    <form className="user-create-form" onSubmit={saveSettings}>
      <label>Minimum eligible suppliers<input type="number" min="2" max="100" step="1" required value={minimumSupplierCount} onChange={event=>setMinimumSupplierCount(event.target.value)}/><small>At least 2 and at most 100 distinct suppliers.</small></label>
      <button className="primary-button" disabled={loading||saving||settings?.minimum_supplier_count===Number(minimumSupplierCount)}>{saving?<LoaderCircle className="spin" size={15}/>:<Check size={15}/>} Save policy</button>
    </form>
  </section>
}

function UserManagementPanel({currentUser}:{currentUser:CurrentUser}) {
  const [users,setUsers] = useState<ManagedUser[]>([])
  const [loading,setLoading] = useState(true)
  const [saving,setSaving] = useState(false)
  const [error,setError] = useState('')
  const [notice,setNotice] = useState('')
  const [form,setForm] = useState({email:'',full_name:'',password:'',role:'REQUESTER' as Exclude<UserRole,'ADMIN'>})

  const loadUsers = useCallback(async () => {
    setLoading(true); setError('')
    try { setUsers(await api.listUsers()) }
    catch(e) { setError(e instanceof Error?e.message:'Could not load user accounts') }
    finally { setLoading(false) }
  },[])
  useEffect(()=>{void loadUsers()},[loadUsers])

  async function createAccount(event:FormEvent) {
    event.preventDefault()
    setSaving(true); setError(''); setNotice('')
    try {
      const user = await api.createUser(form)
      setForm({email:'',full_name:'',password:'',role:'REQUESTER'})
      setNotice(`Created ${user.role.toLowerCase()} account for ${user.email}. Share the initial password securely.`)
      await loadUsers()
    } catch(e) { setError(e instanceof Error?e.message:'Could not create account') }
    finally { setSaving(false) }
  }

  async function toggleActive(user:ManagedUser) {
    setError(''); setNotice('')
    try { await api.setUserActive(user.id,!user.is_active); await loadUsers() }
    catch(e) { setError(e instanceof Error?e.message:'Could not update account') }
  }

  return <section className="user-admin panel">
    <div className="user-admin-heading"><div><h2>Workspace accounts</h2><p>Create accounts and assign least-privilege roles. Only active administrators can manage users.</p></div><button className="secondary-button" disabled={loading} onClick={()=>void loadUsers()}><RefreshCw size={15}/> Refresh</button></div>
    {error&&<div className="auth-error">{error}</div>}
    {notice&&<div className="user-admin-notice">{notice}</div>}
    <div className="user-admin-layout">
      <form className="user-create-form" onSubmit={createAccount}>
        <h3>Create account</h3>
        <label>Full name<input required minLength={2} maxLength={120} value={form.full_name} onChange={e=>setForm({...form,full_name:e.target.value})}/></label>
        <label>Email<input type="email" required maxLength={254} value={form.email} onChange={e=>setForm({...form,email:e.target.value})}/></label>
        <label>Temporary password<input type="password" required minLength={12} maxLength={256} value={form.password} onChange={e=>setForm({...form,password:e.target.value})}/><small>At least 12 characters; share securely and ask the user to change it.</small></label>
        <label>Role<select value={form.role} onChange={e=>setForm({...form,role:e.target.value as Exclude<UserRole,'ADMIN'>})}><option value="REQUESTER">Requester</option><option value="APPROVER">Approver</option></select></label>
        <button className="primary-button" disabled={saving}>{saving?<LoaderCircle className="spin" size={15}/>:<Plus size={15}/>} Create account</button>
      </form>
      <div className="user-admin-list">
        <h3>Accounts</h3>
        {loading?<div className="inline-empty">Loading accounts…</div>:users.map(user=><div className="managed-user" key={user.id}>
          <div className="managed-user-avatar">{user.full_name.slice(0,2).toUpperCase()}</div>
          <div className="managed-user-info"><strong>{user.full_name}{user.id===currentUser.id?' (you)':''}</strong><small>{user.email} · {user.role.toLowerCase()}</small></div>
          <span className={`user-active-state ${user.is_active?'active':'inactive'}`}>{user.is_active?'Active':'Inactive'}</span>
          {user.id!==currentUser.id&&<button className="text-button" onClick={()=>void toggleActive(user)}>{user.is_active?'Deactivate':'Reactivate'}</button>}
        </div>)}
      </div>
    </div>
  </section>
}

function StatCard({icon,label,value,foot}:{icon:ReactNode;label:string;value:string;foot:string}) { return <div className="stat-card"><div className="stat-top"><span className="stat-icon">{icon}</span><span className="stat-foot">{foot}</span></div><div className="stat-value">{value}</div><div className="stat-label">{label}</div></div> }
function Meta({label,value}:{label:string;value:string}) { return <div className="meta-item"><small>{label}</small><strong>{value}</strong></div> }
function Modal({title,children,onClose}:{title:string;children:ReactNode;onClose:()=>void}) { return <div className="modal-backdrop" onMouseDown={e=>{if(e.target===e.currentTarget)onClose()}}><div className="modal"><div className="modal-heading"><h2>{title}</h2><button className="icon-button" onClick={onClose}><X size={18}/></button></div>{children}</div></div> }

function QuoteReviewPanel({requestId,quote,disabled,onSave}:{requestId:number;quote:Quote;disabled:boolean;onSave:(payload:QuoteReviewPayload)=>Promise<void>}) {
  const [expanded,setExpanded] = useState(!quote.source_document_checked)
  const [saving,setSaving] = useState(false)
  const [error,setError] = useState('')
  const [form,setForm] = useState({
    currency:isSupportedCurrency(quote.currency)?quote.currency:'',
    subtotal:String(quote.subtotal),
    tax_amount:String(quote.tax_amount),
    shipping_amount:String(quote.shipping_amount),
    total_amount:String(quote.total_amount),
    delivery_days:String(quote.delivery_days),
    warranty_months:String(quote.warranty_months),
    specification_match:String(quote.specification_match),
    gst_type:quote.gst_type,
    supplier_gstin:quote.supplier_gstin ?? '',
    source_document_checked:false,
  })

  useEffect(()=>setForm({
    currency:isSupportedCurrency(quote.currency)?quote.currency:'',
    subtotal:String(quote.subtotal),
    tax_amount:String(quote.tax_amount),
    shipping_amount:String(quote.shipping_amount),
    total_amount:String(quote.total_amount),
    delivery_days:String(quote.delivery_days),
    warranty_months:String(quote.warranty_months),
    specification_match:String(quote.specification_match),
    gst_type:quote.gst_type,
    supplier_gstin:quote.supplier_gstin ?? '',
    source_document_checked:false,
  }),[quote])

  async function submitReview(event:FormEvent) {
    event.preventDefault()
    if (disabled || !form.source_document_checked || !isSupportedCurrency(form.currency)) return
    setSaving(true); setError('')
    try {
      await onSave({
        source_document_checked:true,
        currency:form.currency,
        subtotal:Number(form.subtotal),
        tax_amount:Number(form.tax_amount),
        shipping_amount:Number(form.shipping_amount),
        total_amount:Number(form.total_amount),
        delivery_days:Number(form.delivery_days),
        warranty_months:Number(form.warranty_months),
        specification_match:Number(form.specification_match),
        gst_type:form.gst_type,
        supplier_gstin:form.supplier_gstin,
      })
      setExpanded(false)
    } catch(e) {
      setError(e instanceof Error ? e.message : 'Could not save quote review')
    } finally { setSaving(false) }
  }

  return <section className="quote-review">
    <div className="quote-review-heading">
      <div>{quote.source_document_checked ? <strong className="review-confirmed"><BadgeCheck size={14}/> Source checked by {quote.source_checked_by || 'reviewer'}</strong> : <strong className="review-pending"><CircleAlert size={14}/> Excluded from comparison until checked</strong>}
        {quote.source_checked_at && <small>{new Date(quote.source_checked_at).toLocaleString()}</small>}
      </div>
      <button type="button" className="text-button" disabled={disabled} onClick={()=>setExpanded(!expanded)}>{expanded?'Hide review':quote.source_document_checked?'Edit review':'Review quote'}</button>
    </div>
    {expanded && <form className="quote-review-form" onSubmit={submitReview}>
      <fieldset disabled={disabled} style={{border:0,padding:0,margin:0,minWidth:0}}>
        <p>Check each value against the original supplier document. Missing values are shown as zero and must be corrected or explicitly confirmed.</p>
        <details className="extracted-source"><summary>Show original extracted text</summary><pre>{quote.extracted_text || 'No extracted text was stored for this quotation.'}</pre></details>
        <a className="source-document-link" href={api.quoteDocumentUrl(requestId,quote.id)} target="_blank" rel="noreferrer">Open original quote: {quote.original_filename}</a>
        <div className="quote-review-grid">
          <label>Currency <small>{fieldSourceLabel(quote.field_sources?.currency)}</small><select required value={form.currency} onChange={e=>setForm({...form,currency:e.target.value})}><option value="">Select verified currency</option><option value="INR">INR</option><option value="USD">USD</option><option value="EUR">EUR</option></select><FieldEvidence quote={quote} field="currency"/></label>
          <label>Base price <small>{fieldSourceLabel(quote.field_sources?.subtotal,quote.subtotal_reported)}</small><input type="number" min="0" step="0.01" required value={form.subtotal} onChange={e=>setForm({...form,subtotal:e.target.value})}/><FieldEvidence quote={quote} field="subtotal"/></label>
          <label>GST amount <small>{fieldSourceLabel(quote.field_sources?.tax_amount,quote.tax_amount_reported)}</small><input type="number" min="0" step="0.01" required value={form.tax_amount} onChange={e=>setForm({...form,tax_amount:e.target.value})}/><FieldEvidence quote={quote} field="tax_amount"/></label>
          <label>Delivery charges <small>{fieldSourceLabel(quote.field_sources?.shipping_amount,quote.shipping_amount_reported)}</small><input type="number" min="0" step="0.01" required value={form.shipping_amount} onChange={e=>setForm({...form,shipping_amount:e.target.value})}/><FieldEvidence quote={quote} field="shipping_amount"/></label>
          <label>Total payable <small>{fieldSourceLabel(quote.field_sources?.total_amount,quote.total_amount_reported)}</small><input type="number" min="0.01" step="0.01" required value={form.total_amount} onChange={e=>setForm({...form,total_amount:e.target.value})}/><FieldEvidence quote={quote} field="total_amount"/></label>
          <label>Delivery time (days) <small>{fieldSourceLabel(quote.field_sources?.delivery_days)}</small><input type="number" min="1" required value={form.delivery_days} onChange={e=>setForm({...form,delivery_days:e.target.value})}/><FieldEvidence quote={quote} field="delivery_days"/></label>
          <label>Warranty (months) <small>{fieldSourceLabel(quote.field_sources?.warranty_months)}</small><input type="number" min="0" required value={form.warranty_months} onChange={e=>setForm({...form,warranty_months:e.target.value})}/><FieldEvidence quote={quote} field="warranty_months"/></label>
          <label>Specification match (%) <small>{fieldSourceLabel(quote.field_sources?.specification_match)}</small><input type="number" min="0" max="100" step="0.1" required value={form.specification_match} onChange={e=>setForm({...form,specification_match:e.target.value})}/><FieldEvidence quote={quote} field="specification_match"/></label>
          <label>GST type <small>{fieldSourceLabel(quote.field_sources?.gst_type)}</small><select value={form.gst_type} onChange={e=>setForm({...form,gst_type:e.target.value as Quote['gst_type']})}><option value="UNSPECIFIED">Not specified</option><option value="IGST">IGST</option><option value="CGST_SGST">CGST + SGST</option></select></label>
          <label>Supplier GSTIN <small>{fieldSourceLabel(quote.field_sources?.supplier_gstin)}</small><input maxLength={15} value={form.supplier_gstin} onChange={e=>setForm({...form,supplier_gstin:e.target.value.toUpperCase().replace(/\s/g,'')})} placeholder="Optional"/></label>
        </div>
        <label className="quote-source-confirm"><input type="checkbox" checked={form.source_document_checked} onChange={e=>setForm({...form,source_document_checked:e.target.checked})} required/> I checked these values against the original supplier quote.</label>
      </fieldset>
      {error && <span className="quote-review-error">{error}</span>}
      <button className="secondary-button" disabled={saving||disabled||!form.source_document_checked}>{saving?<LoaderCircle className="spin" size={15}/>:<Check size={15}/>} Confirm source review</button>
    </form>}
  </section>
}

function FieldEvidence({quote,field}:{quote:Quote;field:string}) {
  const evidence=quote.field_evidence?.[field]
  const source=quote.field_sources?.[field]
  if (!evidence?.source_text && source!=='MISSING' && !(field==='subtotal'&&!quote.subtotal_reported) && !(field==='tax_amount'&&!quote.tax_amount_reported) && !(field==='shipping_amount'&&!quote.shipping_amount_reported) && !(field==='total_amount'&&!quote.total_amount_reported)) return null
  return <span className={`field-evidence ${source==='MISSING'?'missing':''}`}>{source==='MISSING'?'Value missing':evidence?.source_text?`Source: “${evidence.source_text}”`:'No source text captured'}{evidence?.page_number?` · Page ${evidence.page_number}`:''}{evidence?.extraction_method?` · ${extractionMethodLabel(evidence.extraction_method)}`:''}</span>
}
