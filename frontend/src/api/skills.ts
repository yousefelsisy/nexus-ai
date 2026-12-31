import { apiFetch, authFetch, getAccessToken } from './auth'
export interface Skill { id:string; company_id:string|null; name:string; display_name:string|null; description:string|null; instructions:string|null; source:string; source_url:string|null; version:string; vetting_status:string; enabled:boolean; is_builtin:boolean }
export interface EmployeeSkill { id:string; employee_id:string; skill_id:string; enabled:boolean; skill:Skill }
export interface McpServer { id:string; name:string; transport:string; command:string|null; args:string|null; url:string|null; employee_id:string|null; discovered_tools:string|null; health_status:string; has_secret:boolean; enabled:boolean }
// Parse the API error envelope instead of showing raw JSON (sweep
// 2026-12-29 22:54: importing a non-zip skill file bannered the whole
// {"detail":...,"correlation_id":...} body and overflowed phone width).
// apiFetch already throws parsed errors; this covers the raw-fetch zip
// upload, which bypasses it.
const j = async (r:Response)=>{
  if(!r.ok){
    let msg = `Request failed ${r.status}`
    try { const e = await r.json(); msg = e?.error?.message || e?.detail || msg } catch { /* keep generic */ }
    throw Object.assign(new Error(typeof msg === 'string' ? msg : `Request failed ${r.status}`), { status: r.status })
  }
  return r.json()
}
export const listSkills=(cid:string)=>apiFetch(`/skills?company_id=${cid}`).then(j)
export const createSkill=(b:any)=>apiFetch(`/skills`,{method:'POST',body:JSON.stringify(b)}).then(j)
export const importSkill=(b:any)=>apiFetch(`/skills/import`,{method:'POST',body:JSON.stringify(b)}).then(j)
export const importSkillZip=async(cid:string,file:File)=>{const f=new FormData();f.append('file',file);const t=getAccessToken();const base=import.meta.env.VITE_API_BASE??'';const r=await authFetch(`${base}/skills/import-zip?company_id=${cid}`,{method:'POST',headers:{Authorization:`Bearer ${t}`},body:f});return j(r)}
export const patchSkill=(cid:string,id:string,b:any)=>apiFetch(`/skills/${id}?company_id=${cid}`,{method:'PATCH',body:JSON.stringify(b)}).then(j)
export const deleteSkill=(cid:string,id:string)=>apiFetch(`/skills/${id}?company_id=${cid}`,{method:'DELETE'}).then(j)
export const employeeSkills=(cid:string,eid:string)=>apiFetch(`/skills/employees/${eid}?company_id=${cid}`).then(j)
export const assignSkill=(eid:string,b:any)=>apiFetch(`/skills/employees/${eid}`,{method:'POST',body:JSON.stringify(b)}).then(j)
export const toggleEmployeeSkill=(cid:string,eid:string,sid:string,enabled:boolean)=>apiFetch(`/skills/employees/${eid}/${sid}?company_id=${cid}`,{method:'PATCH',body:JSON.stringify({enabled})}).then(j)
export const unassignSkill=(cid:string,eid:string,sid:string)=>apiFetch(`/skills/employees/${eid}/${sid}?company_id=${cid}`,{method:'DELETE'}).then(j)
export const listMcp=(cid:string,eid?:string)=>apiFetch(`/tools/mcp-servers?company_id=${cid}${eid?`&employee_id=${eid}`:''}`).then(j)
export const createMcp=(cid:string,b:any)=>apiFetch(`/tools/mcp-servers?company_id=${cid}`,{method:'POST',body:JSON.stringify(b)}).then(j)
export const patchMcp=(cid:string,id:string,b:any)=>apiFetch(`/tools/mcp-servers/${id}?company_id=${cid}`,{method:'PATCH',body:JSON.stringify(b)}).then(j)
export const deleteMcp=(cid:string,id:string)=>apiFetch(`/tools/mcp-servers/${id}?company_id=${cid}`,{method:'DELETE'}).then(j)
export const discoverMcp=(cid:string,id:string)=>apiFetch(`/tools/mcp-servers/${id}/discover?company_id=${cid}`,{method:'POST'}).then(j)
export const adminBoard=(cid?:string)=>apiFetch(`/admin-board${cid?`?company_id=${cid}`:''}`).then(j)
export const adminAction=(b:any)=>apiFetch(`/admin-board/action`,{method:'POST',body:JSON.stringify(b)}).then(j)
